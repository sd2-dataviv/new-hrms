"""
Phase 15 C: OKRs, check-ins, 1:1s and continuous feedback.

Objectives
  levels         company → department → team → personal; an objective aligns to one of a HIGHER level
                 (a personal one may align straight to the company's); never to itself or below
  key results    rows of `goals` with objective_id (target / current / unit / weight), so the review cycle
                 (15 B) scores them like any goal. An objective's progress = their weighted average
  who sees       company and department objectives: everyone (once out of draft). Team and personal ones:
                 the owner, their manager and the manager's manager, and HR (a team objective also its team)
  who edits      the owner, their manager, or HR. Company: HR. Department: HR or the department head
  check-ins      weekly: KR values (applied to the goals with the goals' rules), confidence, a note.
                 run_daily reminds owners with nothing in 7 days, once per ISO week
1:1s             a manager and a direct report; shared agenda and action items; the manager's private notes
                 are never sent to the report. Completing one with a cadence books the next (open action
                 items carried over). run_daily reminds both the day before
Feedback         praise (public in the feed unless the sender keeps it private) or a suggestion (private:
                 the receiver, the receiver's manager and HR). A company value tag from HR's list.
                 Requests: ask someone about yourself (optionally an objective); answering makes the feedback.
                 Nobody sends feedback to themselves
For 15 B         feedback_summary(db, employee_id, start, end)
"""
from __future__ import annotations

import calendar
import json
import math
import re
from datetime import date, datetime, time, timedelta

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.goal import Goal
from app.services import kpi_updates
from app.models.okr import (CADENCES, CONFIDENCES, FEEDBACK_KINDS, ITEM_KINDS, OBJECTIVE_LEVELS, OBJECTIVE_STATUSES,
                            Feedback, FeedbackRequest, Objective, OkrCheckin, OneOnOne, OneOnOneItem)

RANK = {"company": 3, "department": 2, "team": 1, "personal": 0}
LEVEL_LABELS = {"company": "Company", "department": "Department", "team": "Team", "personal": "Personal"}
CONFIDENCE_LABELS = {"on_track": "On track", "at_risk": "At risk", "off_track": "Off track"}
CHECKIN_DAYS = 7
KR_CATEGORIES = ("kpi", "performance")
SETTINGS_KEY = "feedback_settings"
DEFAULT_VALUES = ["Safety first", "Quality", "Teamwork", "Ownership", "Respect"]
MAX_VALUES = 12


def _err(field: str, msg: str) -> HTTPException:
    loc = [int(p) if p.isdigit() else p for p in field.split(".")]          # "key_results.0.title"
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"}])


def _emp(e: Employee | None) -> dict | None:
    from app.services.profile_photo import version
    return {"id": e.id, "name": e.name, "employee_code": e.employee_code, "photo": version(e)} if e else None


def _iso(d) -> str | None:
    """A stored UTC time, marked as UTC."""
    if d is None:
        return None
    return d.isoformat() + ("Z" if isinstance(d, datetime) and d.tzinfo is None else "")


def _local(d) -> str | None:
    """A wall-clock time (a 1:1's slot) or a date, as entered."""
    return d.isoformat() if d else None


def _whatsapp(db: Session, emp: Employee | None, text: str) -> None:
    """WhatsApp too, if the person opted in (messaging decides; never raises)."""
    from app.services import messaging
    messaging.notify_employee(db, emp, "hr_message", message=text)


def _tell(db: Session, emp_id: int, title: str, message: str, link: str, by: int | None = None,
          whatsapp: bool = False) -> None:
    from app.services.notification_service import notify
    notify(db, emp_id, title=title, message=message, category="performance", link=link, created_by=by, commit=False)
    if whatsapp:
        _whatsapp(db, db.get(Employee, emp_id), f"{title}: {message}")


def _audit(db: Session, action: str, by: int | None, details: dict, rtype: str, rid: int, request=None) -> None:
    from app.services.audit_service import log_action
    log_action(db, action, by, details, request=request, resource_type=rtype, resource_id=rid)


def _clean_text(v, field: str, lo: int, hi: int, msg: str) -> str:
    s = re.sub(r"[ \t]+", " ", str(v or "")).strip()
    if len(s) < lo:
        raise _err(field, msg)
    if len(s) > hi:
        raise _err(field, f"At most {hi} characters")
    return s


# ─────────────────────────────────────────────────────────────── periods

def quarter_of(d: date) -> dict:
    q = (d.month - 1) // 3 + 1
    start = date(d.year, 3 * q - 2, 1)
    end_month = 3 * q
    end = date(d.year, end_month, calendar.monthrange(d.year, end_month)[1])
    return {"label": f"Q{q} {d.year}", "start": start, "end": end}


def parse_period(label: str | None) -> dict | None:
    s = str(label or "").strip().upper()
    m = re.fullmatch(r"Q([1-4])\s*(\d{4})", s)
    if m:
        return quarter_of(date(int(m.group(2)), 3 * int(m.group(1)) - 2, 1))
    m = re.fullmatch(r"(?:FY\s*)?(\d{4})", s)
    if m:
        y = int(m.group(1))
        return {"label": str(y), "start": date(y, 1, 1), "end": date(y, 12, 31)}
    return None


def periods(today: date | None = None) -> list[dict]:
    today = today or date.today()
    cur = quarter_of(today)
    prev = quarter_of(cur["start"] - timedelta(days=1))
    nxt = quarter_of(cur["end"] + timedelta(days=1))
    nxt2 = quarter_of(nxt["end"] + timedelta(days=1))
    year = parse_period(str(today.year))
    return [{**p, "start": p["start"].isoformat(), "end": p["end"].isoformat(), "current": p["label"] == cur["label"]}
            for p in (prev, cur, nxt, nxt2, year)]


# ─────────────────────────────────────────────────────────────── access

class Access:
    """What one person may see and change, computed once per request."""

    def __init__(self, db: Session, user: Employee):
        from app.core.dependencies import team_member_ids
        self.db, self.user = db, user
        self.hr = user.role == "admin"
        self.direct = set(team_member_ids(user, db, stand_in=False))
        self.skip = ({r[0] for r in db.query(Employee.id).filter(Employee.reporting_manager_id.in_(self.direct))}
                     if self.direct else set())
        self.skip.discard(user.id)
        self.is_manager = user.role in ("manager", "admin")

    def manages(self, emp_id: int) -> bool:
        """Edits for: a direct report (the role matters, as in is_manager_of)."""
        return self.is_manager and emp_id in self.direct and emp_id != self.user.id

    def edit(self, o: Objective) -> bool:
        if o.level == "company":
            return self.hr
        return self.hr or o.owner_id == self.user.id or self.manages(o.owner_id)

    def view(self, o: Objective) -> bool:
        if self.edit(o) or o.owner_id == self.user.id:
            return True
        if o.status == "draft":
            return False
        if o.level in ("company", "department"):
            return True
        if o.owner_id in self.direct or o.owner_id in self.skip:      # manager and manager's manager
            return True
        return o.level == "team" and self.user.reporting_manager_id == o.owner_id   # the team sees its objective


def _get_objective(db: Session, acc: Access, oid: int) -> Objective:
    o = db.get(Objective, oid)
    if o is None or not acc.view(o):
        raise HTTPException(404, "Objective not found")
    return o


def get_objective(db: Session, user: Employee, oid: int) -> Objective:
    return _get_objective(db, Access(db, user), oid)


# ─────────────────────────────────────────────────────────────── progress

def key_results(db: Session, o: Objective) -> list[Goal]:
    return db.query(Goal).filter(Goal.objective_id == o.id).order_by(Goal.id).all()


def progress_of(krs: list[Goal]) -> float:
    """The weighted average of the key results' progress (cancelled ones left out)."""
    live = [g for g in krs if g.status != "cancelled"]
    if not live:
        return 0.0
    w = sum(g.weight or 0 for g in live) or 1.0
    return round(sum(g.progress_percentage * (g.weight or 0) for g in live) / w, 1)


def _krs_by_objective(db: Session, ids: list[int]) -> dict[int, list[Goal]]:
    out: dict[int, list[Goal]] = {i: [] for i in ids}
    if ids:
        for g in db.query(Goal).filter(Goal.objective_id.in_(ids)).order_by(Goal.id):
            out.setdefault(g.objective_id, []).append(g)
    return out


def _checkin_base(o: Objective) -> datetime:
    return o.last_checkin_at or o.created_at or datetime.utcnow()


def checkin_due(o: Objective, now: datetime | None = None) -> bool:
    now = now or datetime.utcnow()
    return o.status == "active" and now - _checkin_base(o) >= timedelta(days=CHECKIN_DAYS)


def kr_view(g: Goal) -> dict:
    return {"id": g.id, "title": g.title, "description": g.description, "category": g.category,
            "target_value": g.target_value, "current_value": g.current_value, "unit": g.unit, "weight": g.weight,
            "lower_is_better": bool(g.lower_is_better), "start_value": g.start_value,
            "progress": g.progress_percentage, "status": g.status, "is_overdue": g.is_overdue,
            "due_date": _local(g.due_date), "achieved_at": _iso(g.achieved_at)}


def objective_view(acc: Access, o: Objective, krs: list[Goal], parent: Objective | None = None) -> dict:
    return {"id": o.id, "title": o.title, "description": o.description, "level": o.level,
            "level_label": LEVEL_LABELS.get(o.level, o.level), "owner": _emp(o.owner),
            "department_id": o.department_id, "department": o.department, "parent_id": o.parent_id,
            "parent": ({"id": parent.id, "title": parent.title, "level": parent.level}
                       if parent is not None and acc.view(parent) else None),
            "period": o.period, "start_date": _local(o.start_date), "end_date": _local(o.end_date),
            "status": o.status, "confidence": o.confidence, "last_checkin_at": _iso(o.last_checkin_at),
            "progress": progress_of(krs), "kr_count": len([g for g in krs if g.status != "cancelled"]),
            "checkin_due": checkin_due(o), "can_edit": acc.edit(o), "created_at": _iso(o.created_at)}


def checkin_view(c: OkrCheckin) -> dict:
    return {"id": c.id, "confidence": c.confidence, "note": c.note, "updates": c.updates or [],
            "progress": c.progress, "by": _emp(c.by), "created_at": _iso(c.created_at)}


def objective_detail(db: Session, user: Employee, o: Objective) -> dict:
    acc = Access(db, user)
    krs = key_results(db, o)
    parent = db.get(Objective, o.parent_id) if o.parent_id else None
    out = objective_view(acc, o, krs, parent)
    out["key_results"] = [kr_view(g) for g in krs]
    out["checkins"] = [checkin_view(c) for c in db.query(OkrCheckin).filter(OkrCheckin.objective_id == o.id)
                       .order_by(OkrCheckin.created_at.desc(), OkrCheckin.id.desc()).limit(100)]
    kids = [c for c in db.query(Objective).filter(Objective.parent_id == o.id).order_by(Objective.title) if acc.view(c)]
    kid_krs = _krs_by_objective(db, [c.id for c in kids])
    out["children"] = [objective_view(acc, c, kid_krs.get(c.id, [])) for c in kids]
    out["can_align"] = o.status != "closed"
    return out


# ─────────────────────────────────────────────────────────────── objectives

def _can_lead_team(db: Session, emp: Employee) -> bool:
    if emp.role in ("manager", "admin"):
        return True
    if db.query(Employee.id).filter(Employee.reporting_manager_id == emp.id).first():
        return True
    from app.models.department import Team
    return db.query(Team.id).filter(Team.lead_id == emp.id).first() is not None


def _check_parent(db: Session, acc: Access, level: str, parent_id: int | None, self_id: int | None = None) -> None:
    if parent_id is None:
        return
    if level == "company":
        raise _err("parent_id", "A company objective is the top: it does not align to another")
    parent = db.get(Objective, parent_id)
    if parent is None or not acc.view(parent):
        raise _err("parent_id", "Choose an objective you can see")
    if self_id is not None and parent.id == self_id:
        raise _err("parent_id", "An objective cannot align to itself")
    if parent.status == "closed":
        raise _err("parent_id", "That objective is closed. Choose an open one")
    if RANK[parent.level] <= RANK[level]:
        raise _err("parent_id", f"A {level} objective aligns to a higher one (team, department or company)"
                   if level == "personal" else f"A {level} objective aligns to a higher level")
    seen, cur = set(), parent
    while cur is not None and cur.parent_id is not None:          # never a loop, however the levels were edited
        if cur.parent_id == self_id or cur.parent_id in seen:
            raise _err("parent_id", "That would make a loop: it is aligned under this one")
        seen.add(cur.id)
        cur = db.get(Objective, cur.parent_id)


def _dates(data: dict, cur: Objective | None = None) -> tuple[str | None, date | None, date | None]:
    label = data.get("period", cur.period if cur else None)
    start = data.get("start_date", cur.start_date if cur else None)
    end = data.get("end_date", cur.end_date if cur else None)
    if "period" in data and data.get("period") and ("start_date" not in data and "end_date" not in data):
        p = parse_period(data["period"])
        if p is None:
            raise _err("period", "A quarter like Q4 2026, or a year like 2026")
        label, start, end = p["label"], p["start"], p["end"]
    elif label and (start is None or end is None):
        p = parse_period(label)
        if p is None:
            raise _err("period", "A quarter like Q4 2026, or a year like 2026")
        label, start, end = p["label"], start or p["start"], end or p["end"]
    if not label and start is None and end is None:
        p = quarter_of(date.today())
        label, start, end = p["label"], p["start"], p["end"]
    if start and end and end < start:
        raise _err("end_date", "The end is after the start")
    return (str(label)[:20] if label else None), start, end


def create_objective(db: Session, user: Employee, data: dict, request=None) -> Objective:
    from app.models.department import Department
    acc = Access(db, user)
    level = data.get("level") or "personal"
    if level not in OBJECTIVE_LEVELS:
        raise _err("level", "Company, department, team or personal")
    title = _clean_text(data.get("title"), "title", 3, 200, "What do you want to achieve? (at least 3 letters)")
    status = data.get("status") or "active"
    if status not in ("draft", "active"):
        raise _err("status", "Draft or active")

    owner_id = data.get("owner_id") or user.id
    owner = db.get(Employee, owner_id)
    if owner is None or not owner.is_active:
        raise _err("owner_id", "Choose someone who works here")
    dept_id, dept_name = owner.department_id, owner.department
    if level == "company":
        if not acc.hr:
            raise HTTPException(403, "Only HR sets company objectives")
    elif level == "department":
        dept = db.get(Department, data.get("department_id")) if data.get("department_id") else None
        if dept is None:
            raise _err("department_id", "Choose the department")
        if not acc.hr and dept.head_id != user.id:
            raise HTTPException(403, "HR or the head of the department sets its objectives")
        if not data.get("owner_id"):
            owner_id = dept.head_id or user.id
            owner = db.get(Employee, owner_id)
        elif not acc.hr and owner_id != user.id:
            raise HTTPException(403, "You can only own your department's objective yourself")
        dept_id, dept_name = dept.id, dept.name
    else:
        if not (acc.hr or owner_id == user.id or acc.manages(owner_id)):
            raise HTTPException(403, "You can set objectives for yourself and your direct reports")
        if level == "team" and not _can_lead_team(db, owner):
            raise _err("owner_id" if owner_id != user.id else "level",
                       "A team objective belongs to someone who leads a team")
    _check_parent(db, acc, level, data.get("parent_id"))
    label, start, end = _dates(data)

    o = Objective(title=title, description=(str(data.get("description") or "").strip() or None), level=level,
                  owner_id=owner.id, department_id=dept_id, department=dept_name, parent_id=data.get("parent_id"),
                  period=label, start_date=start, end_date=end, status=status, created_by=user.id)
    db.add(o)
    db.flush()
    for i, kr in enumerate(data.get("key_results") or []):
        _new_kr(db, user, o, kr, field=f"key_results.{i}")
    db.commit()
    db.refresh(o)
    if owner.id != user.id:
        _tell(db, owner.id, "A new objective for you", title, f"/okrs/{o.id}", by=user.id)
        db.commit()
    _audit(db, "objective_created", user.id, {"level": level, "owner_id": owner.id, "title": title},
           "objective", o.id, request)
    return o


def update_objective(db: Session, user: Employee, o: Objective, data: dict, request=None) -> Objective:
    acc = Access(db, user)
    if not acc.edit(o):
        raise HTTPException(403, "Only the owner, their manager or HR changes this objective")
    if "title" in data and data["title"] is not None:
        o.title = _clean_text(data["title"], "title", 3, 200, "What do you want to achieve? (at least 3 letters)")
    if "description" in data:
        o.description = str(data.get("description") or "").strip() or None
    level = data.get("level") or o.level
    if level not in OBJECTIVE_LEVELS:
        raise _err("level", "Company, department, team or personal")
    if level != o.level:
        if (level == "company" or o.level == "company") and not acc.hr:
            raise HTTPException(403, "Only HR sets company objectives")
        if level == "department" and o.department_id is None:
            raise _err("level", "Choose the department first")
        if level == "team" and not _can_lead_team(db, o.owner):
            raise _err("level", "A team objective belongs to someone who leads a team")
        for kid in db.query(Objective).filter(Objective.parent_id == o.id):
            if RANK[kid.level] >= RANK[level]:
                raise _err("level", "Objectives aligned to this one would then be at its level or above it")
    parent_id = data["parent_id"] if "parent_id" in data else o.parent_id
    if parent_id != o.parent_id or level != o.level:
        _check_parent(db, acc, level, parent_id, self_id=o.id)
    o.level, o.parent_id = level, parent_id
    if any(k in data for k in ("period", "start_date", "end_date")):
        o.period, o.start_date, o.end_date = _dates(data, o)
    if data.get("status"):
        if data["status"] not in OBJECTIVE_STATUSES:
            raise _err("status", "Draft, active or closed")
        if data["status"] == "draft" and o.status != "draft":
            raise _err("status", "It is already out; close it instead")
        o.status = data["status"]
    db.commit()
    db.refresh(o)
    _audit(db, "objective_updated", user.id, {k: (str(v) if isinstance(v, date) else v) for k, v in data.items()
                                              if k != "key_results"}, "objective", o.id, request)
    return o


def delete_objective(db: Session, user: Employee, o: Objective, request=None) -> None:
    acc = Access(db, user)
    if not acc.edit(o):
        raise HTTPException(403, "Only the owner, their manager or HR removes this objective")
    if o.status != "draft" and db.query(OkrCheckin.id).filter(OkrCheckin.objective_id == o.id).first():
        raise HTTPException(409, "It has check-ins. Close it instead, so its history stays")
    for g in key_results(db, o):
        db.delete(g)
    _audit(db, "objective_deleted", user.id, {"title": o.title, "level": o.level}, "objective", o.id, request)
    db.delete(o)
    db.commit()


# ─────────────────────────────────────────────────────────────── key results

def _num(v, field: str, msg: str, lo: float | None = None, hi: float | None = None, gt: bool = False) -> float:
    try:
        n = float(v)
    except (TypeError, ValueError):
        raise _err(field, msg) from None
    if n != n or (lo is not None and (n <= lo if gt else n < lo)) or (hi is not None and n > hi):
        raise _err(field, msg)
    return n


def _target_and_start(data: dict, p: str, lower: bool, target=None, start=None) -> tuple[float, float | None]:
    """42: a lower-is-better key result starts above its target, which may be 0."""
    if not lower:
        return _num(target, f"{p}target_value", "The target: a number above 0", lo=0, gt=True), None
    t = _num(target, f"{p}target_value", "The target: 0 or more", lo=0)
    if start is None:
        raise _err(f"{p}start_value", "Where it starts: a number above the target")
    return t, _num(start, f"{p}start_value", "Where it starts: a number above the target", lo=t, gt=True)


def _kr_due(o: Objective, v, field: str) -> date | None:
    """42: a key result is due inside its objective's period (the period's end when not given)."""
    if v in (None, ""):
        return o.end_date
    try:
        d = v if isinstance(v, date) else date.fromisoformat(str(v)[:10])
    except ValueError:
        raise _err(field, "A date, YYYY-MM-DD") from None
    if (o.start_date and d < o.start_date) or (o.end_date and d > o.end_date):
        raise _err(field, f"Within the objective's period ({o.start_date:%d %b} to {o.end_date:%d %b %Y})"
                   if o.start_date and o.end_date else "Within the objective's period")
    return d


def _new_kr(db: Session, user: Employee, o: Objective, data: dict, field: str = "") -> Goal:
    p = f"{field}." if field else ""
    title = _clean_text(data.get("title"), f"{p}title", 3, 200, "What will you measure? (at least 3 letters)")
    lower = bool(data.get("lower_is_better"))
    target, begin = _target_and_start(data, p, lower, data.get("target_value", 100), data.get("start_value"))
    weight = _num(data.get("weight", 1) or 1, f"{p}weight", "Weight: more than 0, up to 10", lo=0, hi=10, gt=True)
    now_v = data.get("current_value")
    start_v = _num(begin if lower and now_v is None else (now_v or 0), f"{p}current_value", "Where it is now: 0 or more", lo=0)
    category = data.get("category") or "kpi"
    if category not in KR_CATEGORIES:
        raise _err(f"{p}category", "A KPI or a performance result")
    due = _kr_due(o, data.get("due_date"), f"{p}due_date")
    g = Goal(employee_id=o.owner_id, assigned_by=user.id, objective_id=o.id, title=title,
             description=(str(data.get("description") or "").strip() or None), category=category,
             target_value=target, current_value=start_v, unit=(str(data.get("unit") or "").strip()[:30] or None),
             lower_is_better=lower, start_value=begin,
             weight=weight, start_date=o.start_date, due_date=due, status="active")
    if g.reaches(g.current_value):
        g.status, g.achieved_at = "achieved", datetime.utcnow()
    db.add(g)
    db.flush()
    return g


def add_key_result(db: Session, user: Employee, o: Objective, data: dict, request=None) -> Goal:
    if not Access(db, user).edit(o):
        raise HTTPException(403, "Only the owner, their manager or HR changes this objective")
    if o.status == "closed":
        raise _err("title", "This objective is closed")
    if db.query(Goal.id).filter(Goal.objective_id == o.id, Goal.status != "cancelled").count() >= 10:
        raise _err("title", "Up to 10 key results; fewer is clearer")
    g = _new_kr(db, user, o, data)
    db.commit()
    db.refresh(g)
    _audit(db, "key_result_added", user.id, {"objective_id": o.id, "goal_id": g.id, "title": g.title}, "goal", g.id, request)
    return g


def _kr_objective(db: Session, user: Employee, gid: int) -> tuple[Goal, Objective, Access]:
    acc = Access(db, user)
    g = db.get(Goal, gid)
    o = db.get(Objective, g.objective_id) if g is not None and g.objective_id else None
    if o is None or not acc.view(o):
        raise HTTPException(404, "Key result not found")
    if not acc.edit(o):
        raise HTTPException(403, "Only the owner, their manager or HR changes this objective")
    return g, o, acc


def update_key_result(db: Session, user: Employee, gid: int, data: dict, request=None) -> Goal:
    g, o, _ = _kr_objective(db, user, gid)
    if o.status == "closed":
        raise HTTPException(409, "This objective is closed: its key results stay as they were")
    cv = data.get("current_value")
    if cv is not None and _num(cv, "current_value", "A number") != float(g.current_value or 0):
        raise _err("current_value", "Use a check-in to update progress")
    if data.get("title") is not None:
        g.title = _clean_text(data["title"], "title", 3, 200, "What will you measure? (at least 3 letters)")
    if "description" in data:
        g.description = str(data.get("description") or "").strip() or None
    lower = bool(g.lower_is_better if data.get("lower_is_better") is None else data["lower_is_better"])
    if data.get("target_value") is not None or data.get("lower_is_better") is not None or "start_value" in data:
        start = data["start_value"] if "start_value" in data else g.start_value
        target = data["target_value"] if data.get("target_value") is not None else g.target_value
        g.target_value, g.start_value = _target_and_start(data, "", lower, target, start)
        g.lower_is_better = lower
    if data.get("weight") is not None:
        g.weight = _num(data["weight"], "weight", "Weight: more than 0, up to 10", lo=0, hi=10, gt=True)
    if "unit" in data:
        g.unit = str(data.get("unit") or "").strip()[:30] or None
    if "due_date" in data:
        g.due_date = _kr_due(o, data.get("due_date"), "due_date")
    if data.get("status"):
        if data["status"] not in ("active", "cancelled"):
            raise _err("status", "Active or cancelled (achieved comes from the progress)")
        g.status = data["status"]
    if g.status == "active" and g.reaches(g.current_value):
        g.status, g.achieved_at = "achieved", g.achieved_at or datetime.utcnow()
    elif g.status == "achieved" and not g.reaches(g.current_value):      # a harder target: not reached yet
        g.status, g.achieved_at = "active", None
    db.commit()
    db.refresh(g)
    _audit(db, "key_result_updated", user.id, {"objective_id": o.id, "goal_id": g.id}, "goal", g.id, request)
    return g


def remove_key_result(db: Session, user: Employee, gid: int, request=None) -> dict:
    """No progress yet: gone. With progress: cancelled, so the history stays."""
    g, o, _ = _kr_objective(db, user, gid)
    if o.status == "closed":
        raise HTTPException(409, "This objective is closed: its key results stay as they were")
    removed = not g.current_value
    if removed:
        db.delete(g)
    else:
        g.status = "cancelled"
    db.commit()
    _audit(db, "key_result_removed", user.id, {"objective_id": o.id, "goal_id": gid, "deleted": removed}, "goal", gid, request)
    return {"id": gid, "deleted": removed, "cancelled": not removed}


def apply_progress(g: Goal, value: float) -> None:
    """The goals module's rule (routers/goals.py update_progress): reaching the target makes it achieved."""
    if g.status == "cancelled":
        raise _err("updates", f"“{g.title}” was cancelled")
    g.current_value = value
    if g.reaches(g.current_value) and g.status == "active":
        g.status = "achieved"
        g.achieved_at = datetime.utcnow()


# ─────────────────────────────────────────────────────────────── check-ins

def checkin(db: Session, user: Employee, o: Objective, updates: list[dict], confidence: str, note: str | None,
            request=None) -> OkrCheckin:
    acc = Access(db, user)
    if not acc.edit(o):
        raise HTTPException(403, "Only the owner, their manager or HR checks in on this objective")
    if o.status != "active":
        raise _err("confidence", "Check in on an active objective")
    if confidence not in CONFIDENCES:
        raise _err("confidence", "How sure are you? On track, at risk or off track")
    note = (str(note or "").strip() or None)
    if note and len(note) > 2000:
        raise _err("note", "At most 2000 characters")
    krs = {g.id: g for g in key_results(db, o)}
    changes = []
    for i, u in enumerate(updates or []):
        g = krs.get(int(u.get("goal_id") or 0))
        if g is None:
            raise _err(f"updates.{i}", "That key result is not on this objective")
        value = _num(u.get("current_value"), f"updates.{i}", "A number: 0 or more", lo=0)
        if g.status == "cancelled" or value == g.current_value:
            continue
        before = g.current_value
        apply_progress(g, value)
        kpi_updates.record(db, g, before, value, user, note, "checkin")
        changes.append({"goal_id": g.id, "title": g.title, "from": before, "to": value, "unit": g.unit,
                        "target": g.target_value})
    now = datetime.utcnow()
    c = OkrCheckin(objective_id=o.id, by_id=user.id, confidence=confidence, note=note, updates=changes,
                   progress=progress_of(list(krs.values())), created_at=now)
    o.confidence, o.last_checkin_at = confidence, now
    db.add(c)
    mgr = o.owner.reporting_manager_id if o.owner else None
    if confidence != "on_track" and mgr and mgr != user.id:
        _tell(db, mgr, f"{CONFIDENCE_LABELS[confidence]}: {o.title}",
              f"{o.owner.name} checked in" + (f": {note[:140]}" if note else ""), f"/okrs/{o.id}", by=user.id)
    db.commit()
    db.refresh(c)
    _audit(db, "okr_checkin", user.id, {"objective_id": o.id, "confidence": confidence, "updates": changes},
           "objective", o.id, request)
    return c


# ─────────────────────────────────────────────────────────────── lists and the tree

def _visible(db: Session, acc: Access, period: str | None, q=None) -> list[Objective]:
    q = q if q is not None else db.query(Objective)
    if period and period != "all":
        q = q.filter(Objective.period == period)
    return [o for o in q.order_by(Objective.created_at.desc()).limit(3000) if acc.view(o)]


def list_objectives(db: Session, user: Employee, scope: str = "mine", period: str | None = None) -> list[dict]:
    acc = Access(db, user)
    q = db.query(Objective)
    if scope == "mine":
        q = q.filter(Objective.owner_id == user.id)
    elif scope == "team":
        ids = acc.direct | acc.skip
        if not ids:
            return []
        q = q.filter(Objective.owner_id.in_(ids))
    elif scope == "company":
        q = q.filter(Objective.level.in_(("company", "department")))
    rows = _visible(db, acc, period, q)
    krs = _krs_by_objective(db, [o.id for o in rows])
    parents = {p.id: p for p in db.query(Objective).filter(Objective.id.in_({o.parent_id for o in rows} - {None}))} \
        if rows else {}
    rows.sort(key=lambda o: (-RANK.get(o.level, 0), o.status == "closed", (o.owner.name if o.owner else ""), o.title))
    return [objective_view(acc, o, krs.get(o.id, []), parents.get(o.parent_id)) for o in rows]


def tree(db: Session, user: Employee, period: str | None = None) -> dict:
    """company → department → team → personal, only what the person may see. An objective whose parent they
    cannot see (or that is not aligned) starts its own branch."""
    acc = Access(db, user)
    rows = [o for o in _visible(db, acc, period) if o.status != "draft" or acc.edit(o)]
    krs = _krs_by_objective(db, [o.id for o in rows])
    nodes = {o.id: {**objective_view(acc, o, krs.get(o.id, [])), "children": []} for o in rows}
    roots = []
    for o in rows:
        n = nodes[o.id]
        if o.parent_id in nodes:
            nodes[o.parent_id]["children"].append(n)
        else:
            roots.append(n)

    def order(lst):
        lst.sort(key=lambda n: (-RANK.get(n["level"], 0), n["status"] == "closed", n["title"].lower()))
        for n in lst:
            order(n["children"])
    order(roots)
    return {"period": period, "roots": roots, "count": len(rows)}


def meta(db: Session, user: Employee, today: date | None = None) -> dict:
    from app.models.department import Department
    acc = Access(db, user)
    depts = db.query(Department).filter(Department.is_active == True)  # noqa: E712
    if not acc.hr:
        depts = depts.filter(Department.head_id == user.id)
    if acc.hr:
        owners = db.query(Employee).filter(Employee.is_active == True).order_by(Employee.name).limit(3000).all()  # noqa: E712
    else:
        ids = [i for i in acc.direct if acc.manages(i)]
        owners = [user, *db.query(Employee).filter(Employee.id.in_(ids), Employee.is_active == True)  # noqa: E712
                  .order_by(Employee.name).all()] if ids else [user]
    return {"levels": [{"value": k, "label": LEVEL_LABELS[k]} for k in OBJECTIVE_LEVELS],
            "confidences": [{"value": k, "label": CONFIDENCE_LABELS[k]} for k in CONFIDENCES],
            "periods": periods(today), "current_period": quarter_of(today or date.today())["label"],
            "can_company": acc.hr, "can_team": acc.hr or _can_lead_team(db, user),
            "departments": [{"id": d.id, "name": d.name, "head_id": d.head_id} for d in depts.order_by(Department.name)],
            "owners": [_emp(e) for e in owners], "is_manager": bool(acc.direct), "is_hr": acc.hr,
            "values": settings(db)["values"]}


# ─────────────────────────────────────────────────────────────── 1:1s

def _next_at(dt: datetime, cadence: str) -> datetime | None:
    if cadence == "weekly":
        return dt + timedelta(days=7)
    if cadence == "fortnightly":
        return dt + timedelta(days=14)
    if cadence == "monthly":
        y, m = (dt.year + 1, 1) if dt.month == 12 else (dt.year, dt.month + 1)
        return dt.replace(year=y, month=m, day=min(dt.day, calendar.monthrange(y, m)[1]))
    return None


def _o3(db: Session, user: Employee, oid: int) -> OneOnOne:
    o = db.get(OneOnOne, oid)
    if o is None or user.id not in (o.manager_id, o.report_id):
        raise HTTPException(404, "1:1 not found")
    return o


def get_one_on_one(db: Session, user: Employee, oid: int) -> OneOnOne:
    return _o3(db, user, oid)


def item_view(i: OneOnOneItem, people: dict) -> dict:
    return {"id": i.id, "kind": i.kind, "text": i.text, "owner": _emp(people.get(i.owner_id)), "owner_id": i.owner_id,
            "done": i.done, "done_at": _iso(i.done_at), "added_by": i.added_by, "carried": i.carried,
            "created_at": _iso(i.created_at)}


def one_on_one_view(o: OneOnOne, user: Employee, detail: bool = False) -> dict:
    """The manager's private notes go to the manager only — never to the report, not even as a flag."""
    mine = user.id == o.manager_id
    other = o.report if mine else o.manager
    open_actions = sum(1 for i in o.items if i.kind == "action" and not i.done)
    out = {"id": o.id, "manager": _emp(o.manager), "report": _emp(o.report), "with": _emp(other),
           "i_am": "manager" if mine else "report", "scheduled_at": _local(o.scheduled_at),
           "duration_minutes": o.duration_minutes, "cadence": o.cadence, "status": o.status,
           "completed_at": _iso(o.completed_at), "previous_id": o.previous_id,
           "agenda_count": sum(1 for i in o.items if i.kind == "agenda"), "open_actions": open_actions,
           "created_at": _iso(o.created_at)}
    if o.status == "cancelled":
        by = {e.id: e for e in (o.manager, o.report) if e}.get(o.cancelled_by)
        out["cancelled"] = {"reason": o.cancel_reason, "by": _emp(by) if by else None, "at": _iso(o.cancelled_at)}
    if detail:
        people = {e.id: e for e in (o.manager, o.report) if e}
        out["shared_notes"] = o.shared_notes
        out["items"] = [item_view(i, people) for i in o.items]
        if mine:
            out["private_notes"] = o.private_notes
    return out


def _when(v, field: str = "scheduled_at") -> datetime:
    if isinstance(v, datetime):
        return v.replace(tzinfo=None, second=0, microsecond=0)
    try:
        return datetime.fromisoformat(str(v)).replace(tzinfo=None, second=0, microsecond=0)
    except (TypeError, ValueError):
        raise _err(field, "Pick the day and time") from None


def _clash(db: Session, o_id: int | None, manager_id: int, report_id: int, at: datetime, dur: int) -> None:
    """409 when one of the two already has a 1:1 (not cancelled) at that time."""
    people = [manager_id, report_id]
    rows = (db.query(OneOnOne).filter(OneOnOne.status != "cancelled",
                                      or_(OneOnOne.manager_id.in_(people), OneOnOne.report_id.in_(people)),
                                      OneOnOne.scheduled_at < at + timedelta(minutes=dur),
                                      OneOnOne.scheduled_at > at - timedelta(minutes=240)))
    for r in rows:
        if r.id != o_id and r.scheduled_at + timedelta(minutes=r.duration_minutes or 30) > at:
            raise HTTPException(409, f"There is already a 1:1 at {r.scheduled_at:%d %b, %H:%M}: pick another time")


def create_one_on_one(db: Session, user: Employee, data: dict, request=None) -> OneOnOne:
    from app.core.dependencies import is_manager_of
    rid = data.get("report_id")
    report = db.get(Employee, rid) if rid else None
    if report is None or not report.is_active:
        raise _err("report_id", "Choose who you are meeting")
    if report.id == user.id or not is_manager_of(user, report.id, db, stand_in=False):
        raise _err("report_id", "1:1s are with your direct reports")
    if not data.get("scheduled_at"):
        raise _err("scheduled_at", "Pick the day and time")
    at = _when(data["scheduled_at"])
    if at < datetime.now() - timedelta(days=1):
        raise _err("scheduled_at", "Pick today or a day ahead")
    cadence = data.get("cadence") or "none"
    if cadence not in CADENCES:
        raise _err("cadence", "Once, weekly, fortnightly or monthly")
    dur = _minutes(data.get("duration_minutes"))
    if not 10 <= dur <= 240:
        raise _err("duration_minutes", "10 minutes to 4 hours")
    _clash(db, None, user.id, report.id, at, dur)
    o = OneOnOne(manager_id=user.id, report_id=report.id, scheduled_at=at, duration_minutes=dur, cadence=cadence,
                 status="scheduled", created_by=user.id)
    db.add(o)
    db.flush()
    for i, t in enumerate(data.get("agenda") or []):
        if str(t or "").strip():
            db.add(OneOnOneItem(one_on_one_id=o.id, kind="agenda",
                                text=_clean_text(t, f"agenda.{i}", 2, 300, "A few words"), added_by=user.id))
    _tell(db, report.id, f"1:1 with {user.name}", f"{at:%d %b, %H:%M}" + ("" if cadence == "none" else f" ({cadence})"),
          f"/one-on-ones/{o.id}", by=user.id)
    db.commit()
    db.refresh(o)
    _audit(db, "one_on_one_created", user.id, {"report_id": report.id, "cadence": cadence}, "one_on_one", o.id, request)
    return o


def _minutes(v, default=30) -> int:
    if v in (None, ""):
        return default
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise _err("duration_minutes", "10 minutes to 4 hours")
    if not math.isfinite(f) or f != int(f):
        raise _err("duration_minutes", "Whole minutes, 10 to 240")
    return int(f)


def update_one_on_one(db: Session, user: Employee, o: OneOnOne, data: dict) -> OneOnOne:
    if "shared_notes" in data:
        s = str(data.get("shared_notes") or "").strip()
        if len(s) > 5000:
            raise _err("shared_notes", "At most 5000 characters")
        o.shared_notes = s or None
    if any(data.get(k) is not None for k in ("scheduled_at", "cadence", "duration_minutes")):
        if o.status != "scheduled":
            raise _err("scheduled_at", "This 1:1 is over")
        if data.get("scheduled_at"):
            at = _when(data["scheduled_at"])
            if at.date() < date.today():
                raise _err("scheduled_at", "Pick today or a day ahead")
            o.scheduled_at = at
        if data.get("cadence"):
            if data["cadence"] not in CADENCES:
                raise _err("cadence", "Once, weekly, fortnightly or monthly")
            if user.id != o.manager_id:
                raise HTTPException(403, "The manager sets how often you meet")
            o.cadence = data["cadence"]
        if data.get("duration_minutes") is not None:
            dur = _minutes(data["duration_minutes"])
            if not 10 <= dur <= 240:
                raise _err("duration_minutes", "10 minutes to 4 hours")
            o.duration_minutes = dur
        if data.get("scheduled_at") or data.get("duration_minutes") is not None:
            _clash(db, o.id, o.manager_id, o.report_id, o.scheduled_at, o.duration_minutes or 30)
        other = o.report_id if user.id == o.manager_id else o.manager_id
        if data.get("scheduled_at"):
            _tell(db, other, "1:1 moved", f"Now {o.scheduled_at:%d %b, %H:%M}", f"/one-on-ones/{o.id}", by=user.id)
    db.commit()
    db.refresh(o)
    return o


def set_private_notes(db: Session, user: Employee, o: OneOnOne, text: str | None) -> OneOnOne:
    if user.id != o.manager_id:
        raise HTTPException(403, "Private notes are the manager's")
    s = str(text or "").strip()
    if len(s) > 5000:
        raise _err("private_notes", "At most 5000 characters")
    o.private_notes = s or None
    db.commit()
    db.refresh(o)
    return o


def add_item(db: Session, user: Employee, o: OneOnOne, kind: str, text: str, owner_id: int | None = None) -> OneOnOneItem:
    if kind not in ITEM_KINDS:
        raise _err("kind", "An agenda point or an action item")
    if o.status in ("cancelled", "completed"):
        raise _err("text", f"This 1:1 was {o.status}")
    text = _clean_text(text, "text", 2, 300, "A few words")
    if kind == "action":
        owner_id = owner_id or user.id
        if owner_id not in (o.manager_id, o.report_id):
            raise _err("owner_id", "One of you two does it")
    else:
        owner_id = None
    if len(o.items) >= 60:
        raise _err("text", "Up to 60 points in one 1:1")
    i = OneOnOneItem(one_on_one_id=o.id, kind=kind, text=text, owner_id=owner_id, added_by=user.id)
    db.add(i)
    other = o.report_id if user.id == o.manager_id else o.manager_id
    if o.status == "scheduled" and kind == "agenda":
        _tell(db, other, f"{user.name} added to your 1:1", text[:140], f"/one-on-ones/{o.id}", by=user.id)
    db.commit()
    db.refresh(i)
    return i


def _item(db: Session, user: Employee, item_id: int) -> tuple[OneOnOneItem, OneOnOne]:
    i = db.get(OneOnOneItem, item_id)
    if i is None:
        raise HTTPException(404, "Not found")
    return i, _o3(db, user, i.one_on_one_id)


def update_item(db: Session, user: Employee, item_id: int, data: dict) -> OneOnOneItem:
    i, o = _item(db, user, item_id)
    if o.status == "cancelled" or (o.status != "scheduled" and (data.get("text") is not None
                                                               or data.get("owner_id") is not None)):
        raise HTTPException(409, f"This 1:1 was {o.status}: its points stay as they were")
    if data.get("done") is not None:
        i.done = bool(data["done"])
        i.done_at = datetime.utcnow() if i.done else None
    if data.get("text") is not None:
        if i.added_by != user.id and user.id != o.manager_id:
            raise HTTPException(403, "Only who added it, or the manager, rewords it")
        i.text = _clean_text(data["text"], "text", 2, 300, "A few words")
    if data.get("owner_id") is not None and i.kind == "action":
        if data["owner_id"] not in (o.manager_id, o.report_id):
            raise _err("owner_id", "One of you two does it")
        i.owner_id = data["owner_id"]
    db.commit()
    db.refresh(i)
    return i


def delete_item(db: Session, user: Employee, item_id: int) -> None:
    i, o = _item(db, user, item_id)
    if o.status != "scheduled":
        raise HTTPException(409, f"This 1:1 was {o.status}: its points stay as they were")
    if i.added_by != user.id and user.id != o.manager_id:
        raise HTTPException(403, "Only who added it, or the manager, removes it")
    db.delete(i)
    db.commit()


def _book_next(db: Session, o: OneOnOne) -> OneOnOne | None:
    from app.core.dependencies import is_manager_of
    at = _next_at(o.scheduled_at, o.cadence)
    if at is None or o.manager is None or not is_manager_of(o.manager, o.report_id, db, stand_in=False):
        return None                                           # the report moved on: the series stops
    nxt = OneOnOne(manager_id=o.manager_id, report_id=o.report_id, scheduled_at=at, duration_minutes=o.duration_minutes,
                   cadence=o.cadence, status="scheduled", previous_id=o.id, created_by=o.manager_id)
    db.add(nxt)
    db.flush()
    for i in o.items:
        if i.kind == "action" and not i.done:
            db.add(OneOnOneItem(one_on_one_id=nxt.id, kind="action", text=i.text, owner_id=i.owner_id,
                                added_by=i.added_by, carried=True))
    return nxt


def complete_one_on_one(db: Session, user: Employee, o: OneOnOne, request=None) -> tuple[OneOnOne, OneOnOne | None]:
    if user.id != o.manager_id:
        raise HTTPException(403, "The manager marks the 1:1 done")
    if o.status != "scheduled":
        raise HTTPException(409, "This 1:1 is already " + o.status)
    o.status, o.completed_at = "completed", datetime.utcnow()
    nxt = _book_next(db, o)
    if nxt is not None:
        _tell(db, o.report_id, f"Next 1:1 with {o.manager.name}", f"{nxt.scheduled_at:%d %b, %H:%M}",
              f"/one-on-ones/{nxt.id}", by=user.id)
    db.commit()
    db.refresh(o)
    _audit(db, "one_on_one_completed", user.id, {"next_id": nxt.id if nxt else None}, "one_on_one", o.id, request)
    return o, nxt


def cancel_one_on_one(db: Session, user: Employee, o: OneOnOne, end_series: bool = False,
                      request=None, reason: str | None = None) -> tuple[OneOnOne, OneOnOne | None]:
    if o.status != "scheduled":
        raise HTTPException(409, "This 1:1 is already " + o.status)
    if end_series and user.id != o.manager_id:
        raise HTTPException(403, "The manager ends the series")
    reason = " ".join((reason or "").split())
    if len(reason) < 3:
        raise _err("reason", "Say why it is cancelled: the other person is told")
    if len(reason) > 300:
        raise _err("reason", "At most 300 characters")
    o.status, o.cancel_reason, o.cancelled_by, o.cancelled_at = "cancelled", reason, user.id, datetime.utcnow()
    nxt = None if end_series else _book_next(db, o)
    other = o.report_id if user.id == o.manager_id else o.manager_id
    _tell(db, other, "1:1 cancelled", f"{o.scheduled_at:%d %b, %H:%M}. Reason: {reason}"
          + (f". Next: {nxt.scheduled_at:%d %b, %H:%M}" if nxt else ""), f"/one-on-ones/{(nxt or o).id}", by=user.id)
    db.commit()
    db.refresh(o)
    _audit(db, "one_on_one_cancelled", user.id, {"end_series": end_series, "reason": reason}, "one_on_one", o.id, request)
    return o, nxt


def list_one_on_ones(db: Session, user: Employee) -> dict:
    from app.core.dependencies import is_manager_of
    rows = (db.query(OneOnOne).filter(or_(OneOnOne.manager_id == user.id, OneOnOne.report_id == user.id))
            .order_by(OneOnOne.scheduled_at.desc()).limit(500).all())
    up = sorted([o for o in rows if o.status == "scheduled"], key=lambda o: o.scheduled_at)
    past = [o for o in rows if o.status != "scheduled"][:100]
    acc = Access(db, user)
    reports = []
    if acc.direct:
        for e in db.query(Employee).filter(Employee.id.in_(acc.direct), Employee.is_active == True).order_by(Employee.name):  # noqa: E712
            if is_manager_of(user, e.id, db, stand_in=False):
                nxt = next((o for o in up if o.report_id == e.id and o.manager_id == user.id), None)
                last = next((o for o in rows if o.report_id == e.id and o.status == "completed"), None)
                reports.append({**_emp(e), "next_id": nxt.id if nxt else None,
                                "next_at": _local(nxt.scheduled_at) if nxt else None,
                                "last_at": _local(last.scheduled_at) if last else None})
    return {"upcoming": [one_on_one_view(o, user) for o in up], "past": [one_on_one_view(o, user) for o in past],
            "reports": reports}


# ─────────────────────────────────────────────────────────────── feedback settings

def settings(db: Session) -> dict:
    from app.models.app_setting import AppSetting
    row = db.get(AppSetting, SETTINGS_KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    vals = saved.get("values") if isinstance(saved.get("values"), list) else DEFAULT_VALUES
    return {"values": [str(v) for v in vals]}


def save_settings(db: Session, values: list) -> dict:
    from app.models.app_setting import AppSetting
    out, seen = [], set()
    for i, v in enumerate(values or []):
        s = re.sub(r"\s+", " ", str(v or "")).strip()
        if not s:
            continue
        if len(s) > 40:
            raise _err(f"values.{i}", "At most 40 characters")
        if s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    if len(out) > MAX_VALUES:
        raise _err("values", f"Up to {MAX_VALUES} values")
    row = db.get(AppSetting, SETTINGS_KEY)
    if row is None:
        db.add(AppSetting(key=SETTINGS_KEY, value=json.dumps({"values": out})))
    else:
        row.value = json.dumps({"values": out})
    db.commit()
    return {"values": out}


# ─────────────────────────────────────────────────────────────── feedback

def can_see_feedback(acc: Access, f: Feedback) -> bool:
    if acc.user.id in (f.from_id, f.to_id):
        return True
    if f.kind == "praise" and f.is_public:
        return True
    if acc.hr:                                       # a scoped HR Head: about people in their entities only
        from app.services import org_scope
        s = org_scope.current(acc.db)
        return s is None or f.to_id in s.employee_ids
    return f.to_id in acc.direct                    # the receiver's manager


def feedback_view(f: Feedback, user: Employee, objectives: dict | None = None) -> dict:
    ob = (objectives or {}).get(f.objective_id)
    return {"id": f.id, "kind": f.kind, "text": f.text, "value_tag": f.value_tag, "is_public": f.is_public,
            "from": _emp(f.sender), "to": _emp(f.receiver), "objective": {"id": ob.id, "title": ob.title} if ob else None,
            "request_id": f.request_id, "mine": f.from_id == user.id, "to_me": f.to_id == user.id,
            "created_at": _iso(f.created_at)}


def _feedback_views(db: Session, user: Employee, rows: list[Feedback]) -> list[dict]:
    acc = Access(db, user)
    ids = {f.objective_id for f in rows} - {None}
    obs = {o.id: o for o in db.query(Objective).filter(Objective.id.in_(ids))} if ids else {}
    obs = {k: o for k, o in obs.items() if acc.view(o)}
    return [feedback_view(f, user, obs) for f in rows]


def give_feedback(db: Session, user: Employee, data: dict, req: FeedbackRequest | None = None, request=None) -> Feedback:
    to_id = req.requester_id if req is not None else data.get("to_id")
    if not to_id:
        raise _err("to_id", "Who is it for?")
    if to_id == user.id:
        raise _err("to_id", "You cannot send feedback to yourself")
    to = db.get(Employee, to_id)
    if to is None or not to.is_active:
        raise _err("to_id", "Choose someone who works here")
    kind = data.get("kind") or "praise"
    if kind not in FEEDBACK_KINDS:
        raise _err("kind", "Praise or a suggestion")
    text = _clean_text(data.get("text"), "text", 3, 2000, "Say what they did, in a few words")
    tag = (str(data.get("value_tag") or "").strip() or None)
    if tag:
        vals = {v.lower(): v for v in settings(db)["values"]}
        if tag.lower() not in vals:
            raise _err("value_tag", "Choose one of the company values")
        tag = vals[tag.lower()]
    objective_id = req.objective_id if req is not None else data.get("objective_id")
    if objective_id and req is None:              # a request's objective was shared by the person asking
        o = db.get(Objective, objective_id)
        if o is None or not Access(db, user).view(o):
            raise _err("objective_id", "Choose an objective you can see")
    # Praise is public unless the sender keeps it private; a suggestion is always private
    public = kind == "praise" and data.get("is_public") is not False
    f = Feedback(from_id=user.id, to_id=to.id, kind=kind, text=text, value_tag=tag, is_public=public,
                 objective_id=objective_id or None, request_id=req.id if req is not None else None)
    db.add(f)
    db.flush()
    _tell(db, to.id, f"Praise from {user.name}" if kind == "praise" else f"Feedback from {user.name}", text[:140],
          "/feedback?tab=received", by=user.id)
    db.commit()
    db.refresh(f)
    _audit(db, "feedback_given", user.id, {"to_id": to.id, "kind": kind, "public": public}, "feedback", f.id, request)
    return f


def set_feedback_visibility(db: Session, user: Employee, fid: int, is_public: bool) -> Feedback:
    f = db.get(Feedback, fid)
    if f is None or not can_see_feedback(Access(db, user), f):
        raise HTTPException(404, "Feedback not found")
    if f.from_id != user.id:
        raise HTTPException(403, "Only who sent it changes who sees it")
    if f.kind != "praise" and is_public:
        raise _err("is_public", "Suggestions stay private")
    f.is_public = bool(is_public) and f.kind == "praise"
    db.commit()
    db.refresh(f)
    return f


def feed(db: Session, user: Employee, limit: int = 50, before_id: int | None = None) -> list[dict]:
    q = db.query(Feedback).filter(Feedback.kind == "praise", Feedback.is_public == True)  # noqa: E712
    if before_id:
        q = q.filter(Feedback.id < before_id)
    return _feedback_views(db, user, q.order_by(Feedback.id.desc()).limit(min(max(limit, 1), 100)).all())


def received(db: Session, user: Employee) -> list[dict]:
    rows = db.query(Feedback).filter(Feedback.to_id == user.id).order_by(Feedback.id.desc()).limit(300).all()
    return _feedback_views(db, user, rows)


def given(db: Session, user: Employee) -> list[dict]:
    rows = db.query(Feedback).filter(Feedback.from_id == user.id).order_by(Feedback.id.desc()).limit(300).all()
    return _feedback_views(db, user, rows)


def about(db: Session, user: Employee, emp_id: int) -> list[dict]:
    """What the viewer may see of the feedback someone received (their manager and HR: all of it)."""
    acc = Access(db, user)
    rows = db.query(Feedback).filter(Feedback.to_id == emp_id).order_by(Feedback.id.desc()).limit(300).all()
    return _feedback_views(db, user, [f for f in rows if can_see_feedback(acc, f)])


def people(db: Session, user: Employee, q: str | None = None) -> list[dict]:
    rows = db.query(Employee).filter(Employee.is_active == True, Employee.id != user.id)  # noqa: E712
    if q and q.strip():
        needle = f"%{q.strip()}%"
        rows = rows.filter(or_(Employee.name.ilike(needle), Employee.employee_code.ilike(needle),
                               Employee.department.ilike(needle)))
    return [{**_emp(e), "department": e.department, "designation": e.designation}
            for e in rows.order_by(Employee.name).limit(50)]


# ─────────────────────────────────────────────────────────────── feedback requests

def request_view(r: FeedbackRequest, user: Employee, objectives: dict | None = None) -> dict:
    ob = (objectives or {}).get(r.objective_id)
    return {"id": r.id, "requester": _emp(r.requester), "asked": _emp(r.asked), "message": r.message,
            "objective": {"id": ob.id, "title": ob.title} if ob else None, "status": r.status,
            "feedback_id": r.feedback_id, "created_at": _iso(r.created_at), "answered_at": _iso(r.answered_at),
            "to_me": r.asked_id == user.id}


def request_feedback(db: Session, user: Employee, data: dict, request=None) -> FeedbackRequest:
    asked_id = data.get("asked_id")
    if not asked_id:
        raise _err("asked_id", "Who do you want to ask?")
    if asked_id == user.id:
        raise _err("asked_id", "Ask someone else, not yourself")
    asked = db.get(Employee, asked_id)
    if asked is None or not asked.is_active:
        raise _err("asked_id", "Choose someone who works here")
    oid = data.get("objective_id") or None
    o = None
    if oid:
        o = db.get(Objective, oid)
        if o is None or o.owner_id != user.id:
            raise _err("objective_id", "Choose one of your own objectives")
    msg = (str(data.get("message") or "").strip() or None)
    if msg and len(msg) > 300:
        raise _err("message", "At most 300 characters")
    dup = db.query(FeedbackRequest).filter(FeedbackRequest.requester_id == user.id, FeedbackRequest.asked_id == asked_id,
                                           FeedbackRequest.status == "pending")
    dup = dup.filter(FeedbackRequest.objective_id == oid) if oid else dup.filter(FeedbackRequest.objective_id.is_(None))
    if dup.first():
        raise HTTPException(409, f"You already asked {asked.name}; they have not answered yet")
    r = FeedbackRequest(requester_id=user.id, asked_id=asked_id, objective_id=oid, message=msg, status="pending")
    db.add(r)
    db.flush()
    _tell(db, asked_id, f"{user.name} asked for your feedback", (f"About “{o.title}”. " if o else "") + (msg or ""),
          "/feedback?tab=requests", by=user.id, whatsapp=False)
    db.commit()
    db.refresh(r)
    _audit(db, "feedback_requested", user.id, {"asked_id": asked_id, "objective_id": oid}, "feedback_request", r.id, request)
    return r


def _request(db: Session, user: Employee, rid: int) -> FeedbackRequest:
    r = db.get(FeedbackRequest, rid)
    if r is None or user.id not in (r.requester_id, r.asked_id):
        raise HTTPException(404, "Request not found")
    return r


def answer_request(db: Session, user: Employee, rid: int, data: dict, request=None) -> Feedback:
    r = _request(db, user, rid)
    if r.asked_id != user.id:
        raise HTTPException(403, "Only the person asked answers it")
    if r.status != "pending":
        raise HTTPException(409, "This request is already " + r.status)
    f = give_feedback(db, user, data, req=r, request=request)
    r.status, r.feedback_id, r.answered_at = "answered", f.id, datetime.utcnow()
    db.commit()
    return f


def decline_request(db: Session, user: Employee, rid: int) -> FeedbackRequest:
    r = _request(db, user, rid)
    if r.asked_id != user.id:
        raise HTTPException(403, "Only the person asked declines it")
    if r.status != "pending":
        raise HTTPException(409, "This request is already " + r.status)
    r.status, r.answered_at = "declined", datetime.utcnow()
    db.commit()
    db.refresh(r)
    return r


def cancel_request(db: Session, user: Employee, rid: int) -> None:
    r = _request(db, user, rid)
    if r.requester_id != user.id or r.status != "pending":
        raise HTTPException(409, "Only a pending request of yours can be withdrawn")
    db.delete(r)
    db.commit()


def requests_of(db: Session, user: Employee) -> dict:
    rows = (db.query(FeedbackRequest).filter(or_(FeedbackRequest.asked_id == user.id, FeedbackRequest.requester_id == user.id))
            .order_by(FeedbackRequest.id.desc()).limit(300).all())
    ids = {r.objective_id for r in rows} - {None}
    obs = {o.id: o for o in db.query(Objective).filter(Objective.id.in_(ids))} if ids else {}
    return {"to_answer": [request_view(r, user, obs) for r in rows if r.asked_id == user.id and r.status == "pending"],
            "asked": [request_view(r, user, obs) for r in rows if r.requester_id == user.id]}


# ─────────────────────────────────────────────────────────────── for the review cycle (15 B)

def _bound(d, end: bool = False) -> datetime | None:
    if d is None:
        return None
    if isinstance(d, datetime):
        return d
    return datetime.combine(d + timedelta(days=1), time.min) if end else datetime.combine(d, time.min)


def feedback_summary(db: Session, employee_id: int, start, end) -> dict:
    """Feedback received in [start, end] (dates inclusive): {praise, suggestions, recent_praise (up to 5),
    items (every message with its sender, newest first, up to 100: the review reads them, not just the counts)}."""
    q = db.query(Feedback).filter(Feedback.to_id == employee_id)
    lo, hi = _bound(start), _bound(end, end=True)
    if lo is not None:
        q = q.filter(Feedback.created_at >= lo)
    if hi is not None:
        q = q.filter(Feedback.created_at < hi) if not isinstance(end, datetime) else q.filter(Feedback.created_at <= hi)
    rows = q.order_by(Feedback.created_at.desc(), Feedback.id.desc()).all()
    praise = [f for f in rows if f.kind == "praise"]
    return {"praise": len(praise), "suggestions": sum(1 for f in rows if f.kind == "suggestion"),
            "recent_praise": [{"from": f.sender.name if f.sender else None, "text": f.text, "at": _iso(f.created_at)}
                              for f in praise[:5]],
            "items": [{"id": f.id, "kind": f.kind, "from": _emp(f.sender) if f.sender else None, "text": f.text,
                       "value_tag": f.value_tag, "at": _iso(f.created_at)} for f in rows[:100]]}


# ─────────────────────────────────────────────────────────────── inbox and reminders

def inbox_items(db: Session, user: Employee, today: date | None = None) -> list[dict]:
    today = today or date.today()
    now = datetime.utcnow()
    out: list[dict] = []
    for o in db.query(Objective).filter(Objective.owner_id == user.id, Objective.status == "active"):
        if not checkin_due(o, now) or (o.start_date and o.start_date > today):
            continue
        base = _checkin_base(o)
        out.append({"kind": "okr_checkin", "id": o.id, "title": f"Check in: {o.title}",
                    "subtitle": (f"Last check-in {base:%d %b}" if o.last_checkin_at else "No check-in yet")
                                + (f" · {o.period}" if o.period else ""),
                    "employee": _emp(user), "created_at": _iso(base),
                    "overdue": now - base >= timedelta(days=2 * CHECKIN_DAYS), "link": f"/okrs/{o.id}", "actions": []})
    for r in (db.query(FeedbackRequest).filter(FeedbackRequest.asked_id == user.id, FeedbackRequest.status == "pending")
              .order_by(FeedbackRequest.created_at).limit(100)):
        o = db.get(Objective, r.objective_id) if r.objective_id else None
        out.append({"kind": "feedback_request", "id": r.id,
                    "title": f"Feedback for {r.requester.name if r.requester else ''}",
                    "subtitle": (f"About “{o.title}”" if o else "About their work") + (f" · {r.message}" if r.message else ""),
                    "employee": _emp(r.requester), "created_at": _iso(r.created_at),
                    "overdue": now - r.created_at >= timedelta(days=7), "link": f"/feedback?tab=requests&request={r.id}",
                    "actions": []})                                  # answered on the Feedback page
    lo, hi = datetime.combine(today, time.min), datetime.combine(today + timedelta(days=2), time.min)
    for o in (db.query(OneOnOne).filter(or_(OneOnOne.manager_id == user.id, OneOnOne.report_id == user.id),
                                        OneOnOne.status == "scheduled", OneOnOne.scheduled_at >= lo,
                                        OneOnOne.scheduled_at < hi).order_by(OneOnOne.scheduled_at)):
        other = o.report if o.manager_id == user.id else o.manager
        day = "today" if o.scheduled_at.date() == today else "tomorrow"
        out.append({"kind": "one_on_one", "id": o.id, "title": f"1:1 with {other.name if other else ''} {day}",
                    "subtitle": f"{o.scheduled_at:%H:%M} · {o.duration_minutes} min"
                                + (f" · {sum(1 for i in o.items if i.kind == 'agenda')} on the agenda" if o.items else ""),
                    "employee": _emp(other), "created_at": _iso(o.created_at), "overdue": False,
                    "link": f"/one-on-ones/{o.id}", "actions": []})
    return out


def _once(db: Session, kind: str, item_id: int, level: int) -> bool:
    from app.models.workflow import ApprovalReminder
    if db.query(ApprovalReminder.id).filter(ApprovalReminder.kind == kind, ApprovalReminder.item_id == item_id,
                                            ApprovalReminder.level == level).first():
        return False
    db.add(ApprovalReminder(kind=kind, item_id=item_id, level=level))
    db.flush()
    return True


def run_daily(db: Session, today: date | None = None) -> dict:
    """Check-in reminders (owners with an active objective and nothing in 7 days; once per ISO week) and
    1:1 reminders to both the day before. Safe to run every hour."""
    today = today or date.today()
    now = datetime.combine(today, datetime.utcnow().time())
    iso = today.isocalendar()
    week = iso[0] * 100 + iso[1]
    due: dict[int, list[Objective]] = {}
    for o in db.query(Objective).filter(Objective.status == "active"):
        if (o.start_date and o.start_date > today) or (o.end_date and o.end_date < today):
            continue
        if now - _checkin_base(o) >= timedelta(days=CHECKIN_DAYS):
            due.setdefault(o.owner_id, []).append(o)
    checkins = 0
    for owner_id, objs in due.items():
        if not _once(db, "okr_checkin", owner_id, week):
            continue
        msg = (f"“{objs[0].title}”" if len(objs) == 1 else f"{len(objs)} objectives") + ": no check-in this week"
        _tell(db, owner_id, "Time for your OKR check-in", msg, f"/okrs/{objs[0].id}" if len(objs) == 1 else "/okrs",
              whatsapp=True)
        checkins += 1
    meetings = 0
    lo = datetime.combine(today + timedelta(days=1), time.min)
    for o in db.query(OneOnOne).filter(OneOnOne.status == "scheduled", OneOnOne.scheduled_at >= lo,
                                       OneOnOne.scheduled_at < lo + timedelta(days=1)):
        if not _once(db, "one_on_one", o.id, 1):
            continue
        for me, other in ((o.manager, o.report), (o.report, o.manager)):
            if me is not None and other is not None:
                _tell(db, me.id, f"1:1 with {other.name} tomorrow", f"{o.scheduled_at:%H:%M}. Add what you want to talk about.",
                      f"/one-on-ones/{o.id}", whatsapp=True)
        meetings += 1
    db.commit()
    return {"okr_checkin_reminders": checkins, "one_on_one_reminders": meetings}
