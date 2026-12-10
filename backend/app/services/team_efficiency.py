"""Roadmap 43 D: team efficiency. A team is a department, a site, a production line or a manager's reports; its
measures sit side by side (no single score), each shown only where the team has the data, against the period
before and the company average. HR sees every team; a manager their own team and the teams under them.

A nightly job keeps each team's month (snapshot), so pages load fast and past months stay as they were; a team
worse than HR's target two months running goes to HR's and the manager's Inbox. Leave never counts against a
team (perf_measures). Desktop activity is shown only when HR switches it on.

    teams(db, viewer, kind)                              the teams the viewer may see
    overview(db, viewer, kind, period, ref)              every team's measures, the change and the company average
    people(db, viewer, kind, key, period, ref)           one team's people, the same measures
    trend(db, viewer, kind, key)                         6 months of each measure
    nightly(db)                                          the job
"""
from __future__ import annotations

import json
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.app_setting import AppSetting
from app.models.employee import Employee
from app.models.leaderboard import TEAM_KINDS, TeamMetricSnapshot
from app.models.location import Location
from app.services import kpi_updates, location_service
from app.services import perf_measures as pm

PERIODS = ("week", "month", "quarter")
TARGETS_KEY = "team_targets"
DESKTOP_KEY = "team_efficiency_desktop"
# key: (label, unit, group, better: "up" / "down" / None)
MEASURES = {
    "present_pct":     ("Present", "%", "Attendance", "up"),
    "late_pct":        ("Late", "%", "Attendance", "down"),
    "absent_pct":      ("Unplanned Absence", "%", "Attendance", "down"),
    "open_corrections": ("Open Corrections", "", "Attendance", "down"),
    "hours_per_day":   ("Hours Worked a Day", "h", "Time", None),
    "ot_hours_per_head": ("OT Hours per Head", "h", "Time", "down"),
    "ot_pending":      ("OT Not Yet Approved", "", "Time", "down"),
    "output_pct":      ("Output Against Target", "%", "Output", "up"),
    "pieces_per_hour": ("Good Pieces per Hour", "", "Output", "up"),
    "reject_pct":      ("Reject", "%", "Output", "down"),
    "kpi_pct":         ("KPI Achievement", "%", "Goals", "up"),
    "okr_pct":         ("Key Results", "%", "Goals", "up"),
    "tasks_on_time_pct": ("Tasks Done on Time", "%", "Work", "up"),
    "tasks_overdue":   ("Overdue Tasks", "", "Work", "down"),
    "decide_hours":    ("Hours to Decide (Median)", "h", "Work", "down"),
    "headcount":       ("Headcount", "", "People", None),
    "leavers":         ("Leavers", "", "People", "down"),
    "open_positions":  ("Open Positions", "", "People", None),
    "training_hours":  ("Training Hours", "h", "People", "up"),
    "incidents":       ("Safety Incidents", "", "Safety", "down"),
    "days_safe":       ("Days Since a Lost-Time Incident", "", "Safety", "up"),
    "active_pct":      ("Desktop Active Time", "%", "Desktop", None),
}
KIND_LABEL = {"department": "Department", "site": "Site", "line": "Production Line", "manager": "Manager's Team"}


def _r(x, n=1):
    return round(float(x), n)


def today_of(db: Session, viewer: Employee | None = None) -> date:
    tz = location_service.timezone_for(db, viewer) if viewer is not None else location_service.FALLBACK_TIMEZONE
    return location_service.now_in(tz).date()


def bounds(period: str, ref: date) -> tuple[date, date]:
    if period == "week":
        start = ref - timedelta(days=ref.weekday())
        return start, start + timedelta(days=6)
    return pm.period_of(period, ref)


def previous(period: str, start: date) -> tuple[date, date]:
    return bounds(period, start - timedelta(days=1))


def label(period: str, start: date) -> str:
    if period == "week":
        return f"Week of {start.strftime('%d %b %Y')}"
    return pm.label(period, start)


# ───────────────────────────────────────────────────────── settings

def _setting(db: Session, key: str, default):
    row = db.get(AppSetting, key)
    try:
        return json.loads(row.value) if row and row.value else default
    except ValueError:
        return default


def settings(db: Session) -> dict:
    return {"targets": _setting(db, TARGETS_KEY, {}), "desktop": bool(_setting(db, DESKTOP_KEY, False))}


def save_settings(db: Session, hr: Employee, data: dict, request=None) -> dict:
    from app.services.audit_service import log_action
    targets = {}
    for k, v in (data.get("targets") or {}).items():
        if k not in MEASURES or MEASURES[k][3] is None:
            raise HTTPException(422, [{"loc": ["body", "targets", k], "msg": "No target for this measure", "type": "value_error"}])
        if v in (None, ""):
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise HTTPException(422, [{"loc": ["body", "targets", k], "msg": "A number", "type": "value_error"}])
        if v < 0 or (MEASURES[k][1] == "%" and v > 100):
            raise HTTPException(422, [{"loc": ["body", "targets", k], "msg": "0 to 100" if MEASURES[k][1] == "%" else "0 or more",
                                       "type": "value_error"}])
        targets[k] = v
    for key, val in ((TARGETS_KEY, targets), (DESKTOP_KEY, bool(data.get("desktop")))):
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=json.dumps(val)))
        else:
            row.value = json.dumps(val)
    db.commit()
    log_action(db, "team_targets_changed", hr.id, {"targets": targets, "desktop": bool(data.get("desktop"))},
               request=request, resource_type="settings")
    return settings(db)


def is_below(measure: str, value, target) -> bool:
    if value is None or target is None:
        return False
    better = MEASURES[measure][3]
    return value < target if better == "up" else value > target if better == "down" else False


# ───────────────────────────────────────────────────────── teams

def _default_site(db: Session):
    return location_service.default_location(db)


def _sites(db: Session) -> dict:
    return {loc.id: loc.name for loc in db.query(Location)}


def _active(db: Session):
    return db.query(Employee).filter(Employee.is_active == True)  # noqa: E712


def team_members(db: Session, kind: str, key: str, start: date, end: date) -> list[Employee]:
    if kind == "department":
        return _active(db).filter(Employee.department == key).all()
    if kind == "site":
        d = _default_site(db)
        sid = int(key)
        here = Employee.location_id == sid
        return _active(db).filter(here | Employee.location_id.is_(None) if d is not None and d.id == sid else here).all()
    if kind == "manager":
        return _active(db).filter(Employee.reporting_manager_id == int(key)).all()
    from app.models.shopfloor import ProductionEntry as P
    ids = {i for (i,) in db.query(P.employee_id).filter(P.line_id == int(key), P.date >= start, P.date <= end)}
    return _active(db).filter(Employee.id.in_(ids or {-1})).all()


def teams(db: Session, viewer: Employee, kind: str, start: date, end: date) -> list[dict]:
    """[{key, name}] of the kind the viewer may see. A manager: their own team and the teams of managers under
    them (manager kind only)."""
    if kind not in TEAM_KINDS:
        raise HTTPException(422, "A department, site, line or manager's team")
    if viewer.role != "admin":
        if kind != "manager":
            raise HTTPException(403, "Managers see their own team and the teams under them")
        ids = {viewer.id} | kpi_updates.under(db, viewer)
        heads = {i for (i,) in db.query(Employee.reporting_manager_id)
                 .filter(Employee.reporting_manager_id.in_(ids), Employee.is_active == True).distinct()}  # noqa: E712
        names = dict(db.query(Employee.id, Employee.name).filter(Employee.id.in_(heads or {-1})))
        return sorted(({"key": str(i), "name": names[i]} for i in heads if i in names), key=lambda t: (t["key"] != str(viewer.id), t["name"]))
    if kind == "department":
        return [{"key": d, "name": d} for (d,) in _active(db).with_entities(Employee.department)
                .filter(Employee.department.isnot(None)).distinct().order_by(Employee.department)]
    if kind == "site":
        d = _default_site(db)
        used = {i or (d.id if d else None) for (i,) in _active(db).with_entities(Employee.location_id).distinct()} - {None}
        names = _sites(db)
        return sorted(({"key": str(i), "name": names[i]} for i in used if i in names), key=lambda t: t["name"])
    if kind == "line":
        from app.models.shopfloor import ProductionLine as L
        return [{"key": str(ln.id), "name": ln.name} for ln in db.query(L).filter(L.is_active == True).order_by(L.name)]  # noqa: E712
    heads = {i for (i,) in _active(db).with_entities(Employee.reporting_manager_id).filter(Employee.reporting_manager_id.isnot(None)).distinct()}
    names = dict(db.query(Employee.id, Employee.name).filter(Employee.id.in_(heads or {-1})))
    return sorted(({"key": str(i), "name": names[i]} for i in heads if i in names), key=lambda t: t["name"])


def _can_see(db: Session, viewer: Employee, kind: str, key: str) -> None:
    if viewer.role == "admin":
        return
    if kind != "manager" or not (str(key).isdigit() and (int(key) == viewer.id or int(key) in kpi_updates.under(db, viewer))):
        raise HTTPException(404, "Team not found")


# ───────────────────────────────────────────────────────── the measures

def _ids(emps):
    return [e.id for e in emps] or [-1]


def measure(db: Session, emps: list[Employee], start: date, end: date, today: date, *, kind: str | None = None,
            key: str | None = None, desktop: bool = False) -> dict:
    """A group's measures over the period; a measure without data is left out."""
    from app.models.attendance import AttendanceLog
    from app.models.learning import Course, CourseAssignment as CA, SessionAttendee, TrainingSession
    from app.models.leave import LeaveRequest
    from app.models.org import OvertimeApproval as OT
    from app.models.shopfloor import ProductionEntry as P, SafetyIncident
    from app.models.task import Task
    from app.models.timesheet import AttendanceCorrection as AC
    out: dict = {}
    ids = _ids(emps)
    out["headcount"] = len(emps)
    if not emps:
        return out
    last = min(end, today)
    att = pm.attendance(db, emps, start, end, today)
    working = sum(a["working"] for a in att.values())
    punch = sum(a["punch_days"] for a in att.values())
    if working:
        out["present_pct"] = _r(sum(a["came"] for a in att.values()) / working * 100)
        out["absent_pct"] = _r(sum(a["absent"] for a in att.values()) / working * 100)
    if punch:
        out["late_pct"] = _r(sum(a["late"] for a in att.values()) / punch * 100)
        mins = sum(a["worked_minutes"] for a in att.values())
        if mins:
            out["hours_per_day"] = _r(mins / punch / 60)
    out["open_corrections"] = db.query(func.count(AC.id)).filter(AC.employee_id.in_(ids), AC.status == "pending",
                                                                  AC.date >= start, AC.date <= end).scalar() or 0
    ot = dict(db.query(OT.status, func.coalesce(func.sum(OT.hours), 0)).filter(OT.employee_id.in_(ids), OT.date >= start,
                                                                              OT.date <= end).group_by(OT.status))
    n_ot = dict(db.query(OT.status, func.count(OT.id)).filter(OT.employee_id.in_(ids), OT.date >= start,
                                                             OT.date <= end).group_by(OT.status))
    if ot:
        out["ot_hours_per_head"] = _r(float(ot.get("approved") or 0) / len(emps), 2)
        out["ot_pending"] = int(n_ot.get("pending") or 0)
    pq = db.query(P).filter(P.date >= start, P.date <= end)
    pq = pq.filter(P.line_id == int(key)) if kind == "line" else pq.filter(P.employee_id.in_(ids))
    good = rej = tgt = on_tgt = 0.0
    makers = set()
    for e in pq:
        good += e.quantity or 0
        rej += e.rejected or 0
        makers.add(e.employee_id)
        if e.target_per_day:
            tgt += e.target_per_day
            on_tgt += e.quantity or 0
    if good + rej:
        out["reject_pct"] = _r(rej / (good + rej) * 100)
        if tgt:
            out["output_pct"] = _r(on_tgt / tgt * 100)
        mins = sum((att.get(i) or {}).get("worked_minutes", 0) for i in makers)
        if mins:
            out["pieces_per_hour"] = _r(good / (mins / 60))
    kpi, kr = pm.goals(db, ids, start, end, today)
    if kpi:
        out["kpi_pct"] = _r(sum(kpi.values()) / len(kpi))
    if kr:
        out["okr_pct"] = _r(sum(kr.values()) / len(kr))
    a = datetime.combine(start, datetime.min.time())
    b = datetime.combine(end + timedelta(days=1), datetime.min.time())
    done = (db.query(Task.completed_at, Task.due_date).filter(Task.employee_id.in_(ids), Task.status == "completed",
                                                              Task.completed_at >= a, Task.completed_at < b,
                                                              Task.due_date.isnot(None)).all())
    if done:
        out["tasks_on_time_pct"] = _r(sum(1 for c, d in done if c.date() <= d) / len(done) * 100)
    out["tasks_overdue"] = db.query(func.count(Task.id)).filter(Task.employee_id.in_(ids), Task.status.in_(("pending", "in_progress")),
                                                                Task.due_date < last).scalar() or 0
    waits = [(d - c).total_seconds() / 3600 for c, d in db.query(LeaveRequest.created_at, LeaveRequest.manager_approved_at)
             .filter(LeaveRequest.employee_id.in_(ids), LeaveRequest.manager_approved_at >= a, LeaveRequest.manager_approved_at < b)
             if c and d]
    for model in (OT, AC):
        waits += [(d - c).total_seconds() / 3600 for c, d in db.query(model.created_at, model.decided_at)
                  .filter(model.employee_id.in_(ids), model.decided_at >= a, model.decided_at < b) if c and d]
    if waits:
        out["decide_hours"] = _r(statistics.median(max(0.0, w) for w in waits))
    out["leavers"] = _leavers(db, kind, key, emps, start, end)
    mins = (db.query(func.coalesce(func.sum(Course.est_minutes), 0)).join(CA, CA.course_id == Course.id)
            .filter(CA.employee_id.in_(ids), CA.status == "completed", CA.completed_at >= a, CA.completed_at < b).scalar() or 0)
    mins += (db.query(func.coalesce(func.sum(TrainingSession.minutes), 0)).join(SessionAttendee, SessionAttendee.session_id == TrainingSession.id)
             .filter(SessionAttendee.employee_id.in_(ids), SessionAttendee.present == True,  # noqa: E712
                     TrainingSession.starts_at >= a, TrainingSession.starts_at < b).scalar() or 0)
    if mins:
        out["training_hours"] = _r(mins / 60)
    if kind in ("site", "line", "department"):
        q = db.query(SafetyIncident)
        if kind == "site":
            q = q.filter(SafetyIncident.location_id == int(key))
        elif kind == "line":
            q = q.filter(SafetyIncident.line_id == int(key))
        rows = q.all()
        if kind == "department":
            mine = set(ids)
            rows = [r for r in rows if mine & set(r.people or [])]
        if rows:
            out["incidents"] = sum(1 for r in rows if a <= r.occurred_at < b)
            lost = [r.occurred_at.date() for r in rows if (r.days_lost or 0) > 0 and r.occurred_at.date() <= last]
            if lost:
                out["days_safe"] = (last - max(lost)).days
    if kind in ("site", "department"):
        out["open_positions"] = _open_positions(db, kind, key)
    if desktop:
        act, idle = db.query(func.coalesce(func.sum(AttendanceLog.active_minutes), 0), func.coalesce(func.sum(AttendanceLog.idle_minutes), 0)) \
            .filter(AttendanceLog.employee_id.in_(ids), AttendanceLog.date >= start, AttendanceLog.date <= last).one()
        if act + idle:
            out["active_pct"] = _r(act / (act + idle) * 100)
    return out


def _leavers(db: Session, kind, key, emps, start: date, end: date) -> int:
    from app.models.exit import ExitCase
    q = (db.query(func.count(ExitCase.id)).join(Employee, Employee.id == ExitCase.employee_id)
         .filter(ExitCase.status == "completed", ExitCase.last_day >= start, ExitCase.last_day <= end))
    if kind == "department":
        q = q.filter(Employee.department == key)
    elif kind == "site":
        q = q.filter(Employee.location_id == int(key))
    elif kind == "manager":
        q = q.filter(Employee.reporting_manager_id == int(key))
    else:
        q = q.filter(Employee.id.in_(_ids(emps)))
    return q.scalar() or 0


def _open_positions(db: Session, kind, key) -> int:
    from app.models.department import Department
    from app.models.recruit import Requisition
    q = db.query(func.coalesce(func.sum(Requisition.headcount), 0)).filter(Requisition.status.in_(("pending", "approved")))
    if kind == "site":
        q = q.filter(Requisition.location_id == int(key))
    elif kind == "department":
        dep = db.query(Department.id).filter(Department.name == key).first()
        if dep is None:
            return 0
        q = q.filter(Requisition.department_id == dep[0])
    else:
        return 0
    return int(q.scalar() or 0)


def _meta(desktop: bool, targets: dict) -> list[dict]:
    return [{"key": k, "label": m[0], "unit": m[1], "group": m[2], "better": m[3], "target": targets.get(k)}
            for k, m in MEASURES.items() if desktop or k != "active_pct"]


# ───────────────────────────────────────────────────────── pages

def _period(period: str, ref: str | None, today: date) -> tuple[date, date]:
    if period not in PERIODS:
        raise HTTPException(422, "A week, month or quarter")
    try:
        r = date.fromisoformat(ref) if ref else today
    except ValueError:
        raise HTTPException(422, "A date like 2026-11-01")
    start, end = bounds(period, r)
    if start > today:
        raise HTTPException(422, "That period has not started")
    return start, end


def _cached_month(db: Session, kind: str, key: str, start: date) -> dict | None:
    rows = db.query(TeamMetricSnapshot).filter(TeamMetricSnapshot.kind == kind, TeamMetricSnapshot.key == key,
                                               TeamMetricSnapshot.month == start).all()
    return {r.measure: r.value for r in rows} or None


def _team_values(db: Session, kind, key, period, start, end, today, desktop) -> dict:
    """A closed month comes from its snapshot when there is one; anything else is worked out now."""
    if period == "month" and end < today:
        got = _cached_month(db, kind, key, start)
        if got is not None:
            return got if desktop else {k: v for k, v in got.items() if k != "active_pct"}
    return measure(db, team_members(db, kind, key, start, end), start, end, today, kind=kind, key=key, desktop=desktop)


def overview(db: Session, viewer: Employee, kind: str, period: str = "month", ref: str | None = None) -> dict:
    today = today_of(db, viewer)
    start, end = _period(period, ref, today)
    p_start, p_end = previous(period, start)
    cfg = settings(db)
    out = []
    for t in teams(db, viewer, kind, start, end):
        now = _team_values(db, kind, t["key"], period, start, end, today, cfg["desktop"])
        before = _team_values(db, kind, t["key"], period, p_start, p_end, today, cfg["desktop"])
        out.append({**t, "values": now, "before": before,
                    "below": [k for k, v in now.items() if is_below(k, v, cfg["targets"].get(k))]})
    company = None
    if viewer.role == "admin":
        everyone = _active(db).all()
        company = measure(db, everyone, start, end, today, desktop=cfg["desktop"])
    return {"kind": kind, "kind_label": KIND_LABEL[kind], "period": period, "start": start.isoformat(), "end": end.isoformat(),
            "label": label(period, start), "previous_label": label(period, p_start), "closed": end < today,
            "measures": _meta(cfg["desktop"], cfg["targets"]), "teams": out, "company": company}


def people(db: Session, viewer: Employee, kind: str, key: str, period: str = "month", ref: str | None = None) -> dict:
    _can_see(db, viewer, kind, key)
    today = today_of(db, viewer)
    start, end = _period(period, ref, today)
    emps = team_members(db, kind, key, start, end)
    if viewer.role != "admin":
        mine = kpi_updates.under(db, viewer)
        emps = [e for e in emps if e.id in mine]
    cfg = settings(db)
    rows = []
    for e in emps:
        v = measure(db, [e], start, end, today, desktop=cfg["desktop"])
        v.pop("headcount", None)
        rows.append({"employee_id": e.id, "name": e.name, "designation": e.designation, "values": v})
    return {"label": label(period, start), "rows": rows,
            "measures": [m for m in _meta(cfg["desktop"], cfg["targets"]) if m["key"] not in ("headcount", "leavers", "open_positions",
                                                                                             "incidents", "days_safe")]}


def trend(db: Session, viewer: Employee, kind: str, key: str, months: int = 6) -> dict:
    """Each measure over the last months (snapshots; this month worked out now)."""
    _can_see(db, viewer, kind, key)
    today = today_of(db, viewer)
    cfg = settings(db)
    start = today.replace(day=1)
    keys = []
    for _ in range(months):
        keys.insert(0, start)
        start = pm.previous("month", start)[0]
    series: dict = defaultdict(list)
    for m in keys:
        end = pm.period_of("month", m)[1]
        vals = _team_values(db, kind, key, "month", m, end, today, cfg["desktop"])
        for k in MEASURES:
            series[k].append(vals.get(k))
    return {"months": [m.strftime("%Y-%m") for m in keys], "series": {k: v for k, v in series.items() if any(x is not None for x in v)},
            "measures": _meta(cfg["desktop"], cfg["targets"])}


# ───────────────────────────────────────────────────────── the job

def store_month(db: Session, start: date, today: date) -> int:
    """Every team's measures for a month, replacing what was kept for it."""
    end = pm.period_of("month", start)[1]
    cfg = settings(db)
    hr = Employee(role="admin")
    n = 0
    for kind in TEAM_KINDS:
        for t in teams(db, hr, kind, start, end):
            vals = measure(db, team_members(db, kind, t["key"], start, end), start, end, today, kind=kind, key=t["key"],
                           desktop=True)
            db.query(TeamMetricSnapshot).filter(TeamMetricSnapshot.kind == kind, TeamMetricSnapshot.key == t["key"],
                                                TeamMetricSnapshot.month == start).delete()
            for k, v in vals.items():
                target = cfg["targets"].get(k)
                db.add(TeamMetricSnapshot(kind=kind, key=t["key"], name=t["name"][:160], month=start, measure=k, value=v,
                                          target=target, below=is_below(k, v, target), people=vals.get("headcount", 0)))
                n += 1
    db.commit()
    return n


def alerts(db: Session, month: date) -> int:
    """A team worse than its target two closed months running: HR and the team's manager are told (once a month)."""
    from app.models.department import Department
    from app.services.notification_service import notify
    before = pm.previous("month", month)[0]
    rows = db.query(TeamMetricSnapshot).filter(TeamMetricSnapshot.month.in_((month, before)), TeamMetricSnapshot.below == True).all()  # noqa: E712
    seen = defaultdict(set)
    for r in rows:
        seen[(r.kind, r.key, r.name, r.measure)].add(r.month)
    hr_ids = [i for (i,) in _active(db).with_entities(Employee.id).filter(Employee.role == "admin")]
    heads = {d.name: d.head_id for d in db.query(Department) if d.head_id}
    told = 0
    for (kind, key, name, k), months in seen.items():
        if len(months) < 2:
            continue
        msg = f"{KIND_LABEL[kind]} {name}: {MEASURES[k][0]} worse than the target in {before.strftime('%B')} and {month.strftime('%B')}."
        to = set(hr_ids) | ({int(key)} if kind == "manager" else {heads[key]} if kind == "department" and key in heads else set())
        for i in to:
            notify(db, i, title=f"Below target two months running: {name}", message=msg, category="task",
                   link=f"/team-efficiency?kind={kind}&team={key}", commit=False)
        told += 1
    db.commit()
    return told


def nightly(db: Session) -> dict:
    """This month so far, and last month (final) when it has not been kept yet; on the 1st the alerts."""
    today = today_of(db)
    this = today.replace(day=1)
    last = pm.previous("month", this)[0]
    out = {"this_month": store_month(db, this, today)}
    if not db.query(TeamMetricSnapshot.id).filter(TeamMetricSnapshot.month == last).first() or today.day == 1:
        out["last_month"] = store_month(db, last, today)
        out["alerts"] = alerts(db, last)
    return out


def workbook(data: dict) -> bytes:
    from app.services.excel import Book
    meas = [m for m in data["measures"] if any(m["key"] in t["values"] for t in data["teams"])]
    rows = [[t["name"]] + [t["values"].get(m["key"], "") for m in meas] for t in data["teams"]]
    if data.get("company"):
        rows.append(["Company"] + [data["company"].get(m["key"], "") for m in meas])
    book = Book()
    book.sheet("Team efficiency", ["Team"] + [f"{m['label']}{' (' + m['unit'] + ')' if m['unit'] else ''}" for m in meas], rows,
               note=f"{data['kind_label']}, {data['label']}")
    return book.bytes()
