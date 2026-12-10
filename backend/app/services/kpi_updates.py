"""Roadmap 43 C: KPI updates. Every change to a goal, KPI or key result's value is kept (who, from, to, when, a
comment); the "KPI Updates" tab lists them for the people the viewer can see, with what is at risk (progress
behind the share of time gone) and what has had no update in 14 days.

    record(db, goal, before, after, by, comment, source)   called where a value changes (no commit)
    feed(db, viewer, ...) / health(db, viewer, ...)         the tab
    weekly(db)                                              the job: managers' summary, owners' reminders
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.dependencies import team_member_ids
from app.models.employee import Employee
from app.models.goal import Goal
from app.models.leaderboard import GoalUpdate

STALE_DAYS = 14
BEHIND = 10.0             # progress more than this many points behind the time gone: at risk
SOURCES = ("progress", "checkin", "key_result")


def record(db: Session, goal: Goal, before, after, by: Employee | None, comment: str | None = None,
           source: str = "progress") -> None:
    if before is not None and float(before) == float(after):
        return
    db.add(GoalUpdate(goal_id=goal.id, employee_id=goal.employee_id, by_id=by.id if by else None,
                      from_value=before, to_value=after, comment=(str(comment or "").strip()[:500] or None),
                      source=source))


def people(db: Session, viewer: Employee, *, department: str | None = None, location_id: int | None = None,
           manager_id: int | None = None) -> list[Employee]:
    """HR: everyone; a manager: everyone under them (all levels); anyone else: themselves."""
    q = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
    if viewer.role != "admin":
        q = q.filter(Employee.id.in_(under(db, viewer) | {viewer.id}))
    if department:
        q = q.filter(Employee.department == department)
    if location_id:
        from app.services import location_service
        d = location_service.default_location(db)
        here = Employee.location_id == location_id
        q = q.filter(or_(here, Employee.location_id.is_(None)) if d is not None and d.id == location_id else here)
    if manager_id:
        q = q.filter(Employee.reporting_manager_id == manager_id)
    return q.all()


def under(db: Session, manager: Employee) -> set[int]:
    """Everyone under a manager, all levels down (their direct reports' reports and so on)."""
    if manager.role not in ("manager", "admin"):
        return set()
    seen, frontier = set(), set(team_member_ids(manager, db))
    while frontier:
        seen |= frontier
        frontier = {i for (i,) in db.query(Employee.id).filter(Employee.reporting_manager_id.in_(frontier))} - seen
    return seen


def _goal_view(g: Goal, today: date) -> dict:
    return {"goal_id": g.id, "title": g.title, "category": "key_result" if g.objective_id else g.category,
            "objective_id": g.objective_id, "unit": g.unit, "target": g.target_value, "current": g.current_value,
            "lower_is_better": bool(g.lower_is_better), "progress": g.progress_percentage, "status": g.status,
            "due_date": g.due_date.isoformat() if g.due_date else None, "time_gone": time_gone(g, today)}


def time_gone(g: Goal, today: date) -> float | None:
    start = g.start_date or (g.created_at.date() if g.created_at else None)
    if not (start and g.due_date) or g.due_date <= start:
        return None
    return round(max(0.0, min(100.0, (today - start).days / (g.due_date - start).days * 100)), 1)


def feed(db: Session, viewer: Employee, today: date, *, department=None, location_id=None, manager_id=None,
         employee_id: int | None = None, days: int = 30, page: int = 1, size: int = 30) -> dict:
    emps = {e.id: e for e in people(db, viewer, department=department, location_id=location_id, manager_id=manager_id)}
    ids = [employee_id] if employee_id in emps else list(emps) if employee_id is None else []
    since = datetime.combine(today - timedelta(days=days), datetime.min.time())
    q = (db.query(GoalUpdate, Goal).join(Goal, Goal.id == GoalUpdate.goal_id)
         .filter(GoalUpdate.employee_id.in_(ids or [-1]), GoalUpdate.created_at >= since))
    total = q.count()
    rows = q.order_by(GoalUpdate.created_at.desc(), GoalUpdate.id.desc()).offset((page - 1) * size).limit(size).all()
    by_ids = {u.by_id for u, _ in rows if u.by_id}
    names = dict(db.query(Employee.id, Employee.name).filter(Employee.id.in_(by_ids or {-1})))
    return {"total": total, "page": page, "size": size, "items": [
        {"id": u.id, "employee_id": u.employee_id, "name": emps[u.employee_id].name,
         "department": emps[u.employee_id].department, "from": u.from_value, "to": u.to_value, "comment": u.comment,
         "source": u.source, "by": names.get(u.by_id), "by_self": u.by_id == u.employee_id,
         "at": u.created_at.isoformat() + "Z", **_goal_view(g, today)} for u, g in rows]}


def health(db: Session, viewer: Employee, today: date, **filters) -> dict:
    """Open goals, KPIs and key results of the viewer's people: at risk (behind the time gone) and with no update
    in 14 days."""
    emps = {e.id: e for e in people(db, viewer, **filters)}
    goals = (db.query(Goal).filter(Goal.employee_id.in_(list(emps) or [-1]), Goal.status == "active",
                                   Goal.category.in_(("kpi", "performance")) | Goal.objective_id.isnot(None))
             .order_by(Goal.due_date.asc().nullslast(), Goal.id).all())
    last = dict(db.query(GoalUpdate.goal_id, func.max(GoalUpdate.created_at))
                .filter(GoalUpdate.goal_id.in_([g.id for g in goals] or [-1])).group_by(GoalUpdate.goal_id))
    stale_at = datetime.combine(today - timedelta(days=STALE_DAYS), datetime.min.time())
    risk, stale = [], []
    for g in goals:
        v = {"employee_id": g.employee_id, "name": emps[g.employee_id].name, **_goal_view(g, today)}
        when = last.get(g.id) or g.updated_at or g.created_at
        v["last_update"] = when.isoformat() + "Z" if when else None
        if v["time_gone"] is not None and v["time_gone"] - v["progress"] > BEHIND:
            risk.append(v)
        if when is None or when < stale_at:
            stale.append(v)
    risk.sort(key=lambda v: v["progress"] - v["time_gone"])
    mine = [{**_goal_view(g, today), "last_update": (last.get(g.id) or g.updated_at or g.created_at).isoformat() + "Z"}
            for g in db.query(Goal).filter(Goal.employee_id == viewer.id, Goal.status == "active",
                                           Goal.category.in_(("kpi", "performance")) | Goal.objective_id.isnot(None))
            .order_by(Goal.due_date.asc().nullslast(), Goal.id)]
    return {"open": len(goals), "at_risk": risk[:100], "at_risk_count": len(risk), "stale": stale[:100],
            "stale_count": len(stale), "stale_days": STALE_DAYS, "behind": BEHIND, "mine": mine,
            "team": viewer.role in ("manager", "admin")}


def options(db: Session, viewer: Employee) -> dict:
    from app.models.location import Location
    emps = people(db, viewer)
    locs = {loc.id: loc.name for loc in db.query(Location)}
    mgr_ids = {e.reporting_manager_id for e in emps if e.reporting_manager_id}
    mgrs = dict(db.query(Employee.id, Employee.name).filter(Employee.id.in_(mgr_ids or {-1})))
    return {"departments": sorted({e.department for e in emps if e.department}),
            "sites": sorted(({"id": i, "name": locs[i]} for i in {e.location_id for e in emps} if i in locs),
                            key=lambda x: x["name"]),
            "managers": sorted(({"id": i, "name": n} for i, n in mgrs.items()), key=lambda x: x["name"]),
            "people": sorted(({"id": e.id, "name": e.name} for e in emps), key=lambda x: x["name"])}


def weekly(db: Session, today: date) -> dict:
    """Mondays: each manager gets a summary of their people's updates, at-risk and stale goals; each owner of a
    goal with no update in 14 days gets one reminder."""
    from app.services.notification_service import notify
    week = datetime.combine(today - timedelta(days=7), datetime.min.time())
    stale_at = datetime.combine(today - timedelta(days=STALE_DAYS), datetime.min.time())
    goals = (db.query(Goal).join(Employee, Employee.id == Goal.employee_id)
             .filter(Employee.is_active == True, Goal.status == "active",  # noqa: E712
                     Goal.category.in_(("kpi", "performance")) | Goal.objective_id.isnot(None)).all())
    last = dict(db.query(GoalUpdate.goal_id, func.max(GoalUpdate.created_at)).group_by(GoalUpdate.goal_id))
    by_owner: dict = defaultdict(list)
    for g in goals:
        when = last.get(g.id) or g.updated_at or g.created_at
        if when is None or when < stale_at:
            by_owner[g.employee_id].append(g)
    reminded = 0
    for eid, gs in by_owner.items():
        notify(db, eid, title="Time to update your goals",
               message=f"{len(gs)} with no update in {STALE_DAYS} days: " + ", ".join(g.title for g in gs[:3]),
               category="task", link="/performance?tab=kpi", commit=False)
        reminded += 1
    summaries = 0
    for m in db.query(Employee).filter(Employee.is_active == True, Employee.role == "manager"):  # noqa: E712
        ids = under(db, m)
        if not ids:
            continue
        mine = [g for g in goals if g.employee_id in ids]
        if not mine:
            continue
        n = db.query(func.count(GoalUpdate.id)).filter(GoalUpdate.employee_id.in_(ids), GoalUpdate.created_at >= week).scalar()
        risk = sum(1 for g in mine if (t := time_gone(g, today)) is not None and t - g.progress_percentage > BEHIND)
        stale = sum(len(by_owner.get(i, [])) for i in ids)
        notify(db, m.id, title="KPI updates this week",
               message=f"{n} updates; {risk} at risk; {stale} with no update in {STALE_DAYS} days.",
               category="general", link="/performance?tab=kpi", commit=False)
        summaries += 1
    db.commit()
    return {"reminded": reminded, "summaries": summaries}
