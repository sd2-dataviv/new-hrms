"""
The shop floor (Phase 7 D): what payroll and the screens need.

  production_pay     the month's piece-rate pay ("piece" pay basis: every good piece at its rate)
                     or production incentive (anyone else: good pieces above the day's target)
  canteen_total      the month's meals, deducted with payroll
  staffing           a day at a site: each line's headcount and skills against who is in
  expiring_skills    certificates (forklift, ...) running out
  safety_summary     days since the last lost-time injury, this month's incidents, PPE due
"""
import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session, joinedload

from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.models.shopfloor import (
    INCIDENT_LABELS,
    CanteenMeal,
    EmployeeSkill,
    PPEIssue,
    ProductionEntry,
    ProductionLine,
    SafetyIncident,
    Skill,
)


def month_range(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def rates_of(e: ProductionEntry) -> tuple:
    """(rate, target a day, incentive rate) stored on the entry; the operation's live ones for old entries."""
    if e.rate is not None:
        return e.rate, e.target_per_day, e.incentive_rate
    r = e.piece_rate
    return r.rate, r.target_per_day, r.incentive_rate


def snapshot_rates(e: ProductionEntry, r) -> None:
    e.rate, e.target_per_day, e.incentive_rate = r.rate, r.target_per_day, r.incentive_rate


def _by_operation(db: Session, employee: Employee, first: date, last: date, piece: bool) -> dict:
    by_op: dict = {}
    for e in (db.query(ProductionEntry).options(joinedload(ProductionEntry.piece_rate))
              .filter(ProductionEntry.employee_id == employee.id, ProductionEntry.date >= first,
                      ProductionEntry.date <= last)):
        r = e.piece_rate
        good = max(0.0, float(e.quantity or 0))
        rate, target, extra = rates_of(e)
        above = max(0.0, good - float(target)) if target and extra else 0.0
        if piece:
            pay = good * float(rate or 0)
        else:
            pay = above * float(extra or 0)
        row = by_op.setdefault(r.id, {"code": r.code, "name": r.name, "good": 0.0, "rejected": 0.0, "above": 0.0,
                                      "pay": 0.0})
        row["good"] += good
        row["rejected"] += float(e.rejected or 0)
        row["above"] += above
        row["pay"] += pay
    return by_op


def production_pay(db: Session, employee: Employee, year: int, month: int) -> tuple[float, list[dict]]:
    """(amount, [{"code", "name", "good", "rejected", "pay"}]) for the month, per operation."""
    first, last = month_range(year, month)
    piece = (employee.pay_basis or "monthly") == "piece"
    items = [{k: v[k] for k in ("code", "name", "good", "rejected")} | {"pay": round(v["pay"], 2)}
             for v in _by_operation(db, employee, first, last, piece).values() if v["pay"] or piece]
    return round(sum(i["pay"] for i in items), 2), items


def above_target(db: Session, employee: Employee, first: date, last: date) -> tuple[float, float]:
    """Phase 7: (incentive, pieces above the day's targets) between the dates for a non-piece worker, at the rates
    stored on each entry; nothing for a piece worker (their pieces are their pay)."""
    if (employee.pay_basis or "monthly") == "piece":
        return 0.0, 0.0
    ops = _by_operation(db, employee, first, last, False).values()
    return round(sum(v["pay"] for v in ops), 2), round(sum(v["above"] for v in ops), 3)


def canteen_total(db: Session, employee_id: int, year: int, month: int) -> tuple[float, int]:
    first, last = month_range(year, month)
    meals = (db.query(CanteenMeal).filter(CanteenMeal.employee_id == employee_id, CanteenMeal.date >= first,
                                          CanteenMeal.date <= last).all())
    return round(sum(float(m.price or 0) for m in meals), 2), len(meals)


def staffing(db: Session, day: date, location_id: int | None = None) -> list[dict]:
    """Each active line: who belongs to it, who is in today (a check-in), and the
    gaps against its headcount and each skill requirement."""
    q = db.query(ProductionLine).filter(ProductionLine.is_active == True)  # noqa: E712
    if location_id:
        q = q.filter(ProductionLine.location_id == location_id)
    lines = q.order_by(ProductionLine.name).all()
    if not lines:
        return []
    members = defaultdict(list)
    for e in db.query(Employee).filter(Employee.is_active == True,  # noqa: E712
                                       Employee.line_id.in_([l.id for l in lines])):
        members[e.line_id].append(e)
    ids = [e.id for es in members.values() for e in es]
    present = {l.employee_id for l in db.query(AttendanceLog).filter(AttendanceLog.employee_id.in_(ids or [-1]),
                                                                     AttendanceLog.date == day,
                                                                     AttendanceLog.login_time.isnot(None))}
    skills = defaultdict(dict)                                # employee -> skill -> (level, valid)
    for s in db.query(EmployeeSkill).filter(EmployeeSkill.employee_id.in_(ids or [-1])):
        valid = s.certified_until is None or s.certified_until >= day
        skills[s.employee_id][s.skill_id] = s.level if valid else 0
    names = {s.id: s.name for s in db.query(Skill)}
    out = []
    for l in lines:
        here = [e for e in members[l.id] if e.id in present]
        gaps = []
        if l.headcount and len(here) < l.headcount:
            gaps.append(f"{l.headcount - len(here)} short of {l.headcount}")
        reqs = []
        for r in l.requirements or []:
            have = sum(1 for e in here if skills[e.id].get(r["skill_id"], 0) >= int(r.get("min_level", 1)))
            need = int(r.get("count", 1))
            reqs.append({"skill_id": r["skill_id"], "skill": names.get(r["skill_id"], "?"),
                         "min_level": int(r.get("min_level", 1)), "need": need, "have": have})
            if have < need:
                gaps.append(f"{names.get(r['skill_id'], 'a skill')} (level {r.get('min_level', 1)}+): "
                            f"{have} of {need}")
        out.append({"line_id": l.id, "line": l.name, "location_id": l.location_id, "headcount": l.headcount,
                    "members": len(members[l.id]), "present": len(here),
                    "present_names": sorted(e.name for e in here),
                    "absent_names": sorted(e.name for e in members[l.id] if e.id not in present),
                    "requirements": reqs, "gaps": gaps, "ok": not gaps})
    return out


def expiring_skills(db: Session, within_days: int = 30, today: date | None = None) -> list[dict]:
    today = today or date.today()
    out = []
    for s in (db.query(EmployeeSkill).options(joinedload(EmployeeSkill.skill))
              .filter(EmployeeSkill.certified_until.isnot(None),
                      EmployeeSkill.certified_until <= today + timedelta(days=within_days))
              .order_by(EmployeeSkill.certified_until)):
        emp = db.get(Employee, s.employee_id)
        if emp is None or not emp.is_active:
            continue
        out.append({"employee_id": emp.id, "name": emp.name, "skill": s.skill.name if s.skill else "?",
                    "certified_until": s.certified_until.isoformat(),
                    "days_left": (s.certified_until - today).days})
    return out


def safety_summary(db: Session, today: date | None = None) -> dict:
    today = today or date.today()
    first = today.replace(day=1)
    incidents = db.query(SafetyIncident).all()
    lost = [i for i in incidents if i.kind == "lost_time"]
    last_lost = max((i.occurred_at for i in lost), default=None)
    month = [i for i in incidents if i.occurred_at.date() >= first]
    by_kind = {k: sum(1 for i in month if i.kind == k) for k in INCIDENT_LABELS}
    ppe = (db.query(PPEIssue).options(joinedload(PPEIssue.employee))
           .filter(PPEIssue.replace_by.isnot(None), PPEIssue.replace_by <= today + timedelta(days=14))
           .order_by(PPEIssue.replace_by).all())
    # Only the latest issue of each item per person counts (a replaced one is done)
    latest = {}
    for p in db.query(PPEIssue).order_by(PPEIssue.issued_on):
        latest[(p.employee_id, p.item.lower())] = p.id
    due = [{"id": p.id, "employee_id": p.employee_id, "name": p.employee.name if p.employee else None, "item": p.item,
            "replace_by": p.replace_by.isoformat(), "overdue": p.replace_by < today}
           for p in ppe if latest.get((p.employee_id, p.item.lower())) == p.id
           and p.employee is not None and p.employee.is_active]
    return {"days_since_lost_time": (today - last_lost.date()).days if last_lost else None,
            "last_lost_time": last_lost.isoformat() if last_lost else None,
            "this_month": by_kind, "open": sum(1 for i in incidents if i.status == "open"),
            "days_lost_this_month": round(sum(float(i.days_lost or 0) for i in month), 1),
            "ppe_due": due}
