"""Roadmap 43 C + D: the measures leaderboards and team figures share, all from data the app already keeps.

Leave of any kind never lowers a measure: attendance is counted over the days a person was expected to work
and was not on leave, output against the target of the days they worked. Nothing here writes.

    period_of(kind, ref) / parse(kind, key) / label(kind, start)   month or quarter bounds and names
    attendance(db, emps, start, end, today)    per person: working days, came, on time, absent, worked minutes
    values(db, emps, start, end, today, keys)  per person: {measure: value}; a measure without data is left out
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.goal import Goal

MEASURES = {
    "kpi":         {"label": "KPI Achievement", "unit": "%", "scale": "percent",
                    "help": "Weighted progress of goals and KPIs due in the period"},
    "key_results": {"label": "Key Results", "unit": "%", "scale": "percent",
                    "help": "Progress of key results on objectives running in the period"},
    "present":     {"label": "Present", "unit": "%", "scale": "percent",
                    "help": "Days in, of the working days (leave days are not counted)"},
    "punctuality": {"label": "On Time", "unit": "%", "scale": "percent",
                    "help": "Days in on time, of the days in"},
    "output":      {"label": "Output Against Target", "unit": "%", "scale": "best",
                    "help": "Good pieces against the day's target; the best on the board gets full points"},
    "quality":     {"label": "Good Pieces", "unit": "%", "scale": "percent",
                    "help": "Good pieces of all made (100 less the reject %)"},
    "courses":     {"label": "Courses Finished", "unit": "", "scale": "best",
                    "help": "Courses finished in the period; the most on the board gets full points"},
    "awards":      {"label": "Awards Won", "unit": "", "scale": "best",
                    "help": "Awards won in the period"},
    "praise":      {"label": "Praise Received", "unit": "", "scale": "best",
                    "help": "Public praise received in the period"},
}
COUNTS = ("courses", "awards", "praise")          # 0 is a value (everyone eligible has one)
MIN_DAYS = 10                                     # fewer working days in the period: left out
DAY_MEASURES = {"present", "punctuality", "output", "quality"}   # boards with these need MIN_DAYS
CAME = ("present", "late", "half_day", "wfh")
NOT_WORK = ("holiday", "weekend", "not_joined", "left", "upcoming", "not_checked_in", "before_go_live")
_MONTH = re.compile(r"^(\d{4})-(\d{2})$")
_QUARTER = re.compile(r"^(\d{4})-Q([1-4])$")


def _r(x, n=1):
    return round(float(x), n)


def period_of(kind: str, ref: date) -> tuple[date, date]:
    if kind == "quarter":
        m = (ref.month - 1) // 3 * 3 + 1
        start = date(ref.year, m, 1)
        nxt = date(ref.year + (m + 3 > 12), (m + 2) % 12 + 1, 1)
    else:
        start = ref.replace(day=1)
        nxt = date(ref.year + (ref.month == 12), ref.month % 12 + 1, 1)
    return start, nxt - timedelta(days=1)


def key_of(kind: str, start: date) -> str:
    return f"{start.year}-Q{(start.month - 1) // 3 + 1}" if kind == "quarter" else start.strftime("%Y-%m")


def label(kind: str, start: date) -> str:
    return f"Q{(start.month - 1) // 3 + 1} {start.year}" if kind == "quarter" else start.strftime("%B %Y")


def parse(kind: str, key: str | None, today: date) -> tuple[date, date] | None:
    """A period key ("2026-11", "2026-Q4") to its bounds; None when it is not one."""
    if not key:
        return period_of(kind, today)
    m = _QUARTER.match(key) if kind == "quarter" else _MONTH.match(key)
    if not m:
        return None
    y, n = int(m.group(1)), int(m.group(2))
    if not 2000 <= y <= 2100 or (kind != "quarter" and not 1 <= n <= 12):
        return None
    return period_of(kind, date(y, (n - 1) * 3 + 1 if kind == "quarter" else n, 1))


def previous(kind: str, start: date) -> tuple[date, date]:
    return period_of(kind, start - timedelta(days=1))


def _months(start: date, end: date) -> list[str]:
    out, d = [], start.replace(day=1)
    while d <= end:
        out.append(d.strftime("%Y-%m"))
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return out


# ───────────────────────────────────────────────────────── attendance

def attendance(db: Session, emps: list[Employee], start: date, end: date, today: date) -> dict[int, dict]:
    """Per person: working (expected days, leave left out), came (half days count half), on_time, late, absent,
    leave days, punch days and worked minutes, from today's statuses (the one rule every attendance view uses)."""
    from app.services import attendance_status
    from app.services.payroll_service import worked_minutes_of
    from app.models.attendance import AttendanceLog
    out = {e.id: {"working": 0.0, "came": 0.0, "punch_days": 0, "late": 0, "absent": 0, "leave": 0.0,
                  "worked_minutes": 0} for e in emps}
    last = min(end, today)
    first = db.query(func.min(AttendanceLog.date)).scalar()     # before the company kept attendance: no data, not absent
    if first is None:
        return out
    start = max(start, first)
    if not emps or last < start:
        return out
    for eid, days in attendance_status.statuses_for_range_many(db, emps, start, last).items():
        a = out[eid]
        for _, (st, row) in days.items():
            s = st.status
            if s in NOT_WORK:
                continue
            if s in CAME:
                half = 0.5 if (s == "half_day" or st.half_leave) else 1.0
                a["came"] += half
                a["working"] += half
                if st.half_leave:
                    a["leave"] += 0.5
                if s != "wfh":
                    a["punch_days"] += 1
                    a["late"] += s == "late"
                if row is not None:
                    a["worked_minutes"] += worked_minutes_of(row) or 0
            elif s == "absent":
                a["absent"] += 1
                a["working"] += 1
            elif s in ("no_punch", "needs_check"):  # 45 E / 47 A: expected but not recorded
                a["working"] += 1
            elif st.leave:
                a["leave"] += 0.5 if st.half_leave else 1.0
                if st.half_leave:                   # the other half: expected, not in
                    a["working"] += 0.5
    return out


# ───────────────────────────────────────────────────────── the rest

def _weighted(rows) -> dict[int, float]:
    tot, wsum = defaultdict(float), defaultdict(float)
    for eid, p, w in rows:
        tot[eid] += p * w
        wsum[eid] += w
    return {k: tot[k] / wsum[k] for k in tot if wsum[k] > 0}


def _pct(g, value: float) -> float:
    """A goal's progress % at this value (the same rule as Goal.progress_percentage)."""
    t = float(g.target_value or 0)
    if g.lower_is_better:
        span = float(g.start_value or 0) - t
        return round(min(max((float(g.start_value or 0) - value) / span * 100, 0.0), 100.0), 1) if span > 0 else 0.0
    return round(min(value / t * 100, 100.0), 1) if t else 0.0


def _as_of(db: Session, gs: list, end: date, today: date) -> dict[int, float | None]:
    """Each goal's progress % at the period's end: today's for an open period; a closed one takes the last update
    by then (None: the goal did not exist yet). Goals with no update history keep today's value."""
    if end >= today or not gs:
        return {g.id: g.progress_percentage for g in gs}
    from app.models.leaderboard import GoalUpdate
    cut = datetime.combine(end + timedelta(days=1), datetime.min.time())
    hist = defaultdict(list)
    for u in (db.query(GoalUpdate).filter(GoalUpdate.goal_id.in_([g.id for g in gs]))
              .order_by(GoalUpdate.created_at, GoalUpdate.id)):
        hist[u.goal_id].append(u)
    out = {}
    for g in gs:
        if g.created_at and g.created_at >= cut:
            out[g.id] = None
            continue
        ups = hist.get(g.id)
        if not ups:
            out[g.id] = g.progress_percentage
            continue
        before = [u for u in ups if u.created_at < cut]
        v = before[-1].to_value if before else (ups[0].from_value if ups[0].from_value is not None
                                                else (g.start_value or 0.0) if g.lower_is_better else 0.0)
        out[g.id] = _pct(g, float(v))
    return out


def goals(db: Session, ids: list[int], start: date, end: date, today: date | None = None) -> tuple[dict, dict]:
    """(kpi, key_results): weighted progress % of goals / KPIs due in the period (or open), and of key results
    on objectives running in it, as they stood at the period's end. Cancelled ones are left out; a missed one
    counts at its progress."""
    from app.models.okr import Objective
    today = today or date.today()
    plain_q = (db.query(Goal).filter(Goal.employee_id.in_(ids), Goal.status != "cancelled", Goal.objective_id.is_(None),
                                     Goal.category.in_(("kpi", "performance")))
               .filter((Goal.start_date.is_(None)) | (Goal.start_date <= end))
               .filter((Goal.due_date.is_(None)) | (Goal.due_date >= start))).all()
    kr_q = (db.query(Goal).join(Objective, Objective.id == Goal.objective_id)
            .filter(Goal.employee_id.in_(ids), Goal.status != "cancelled", Objective.status.in_(("active", "closed")))
            .filter((Objective.start_date.is_(None)) | (Objective.start_date <= end))
            .filter((Objective.end_date.is_(None)) | (Objective.end_date >= start))).all()
    pct = _as_of(db, plain_q + kr_q, end, today)
    plain = [(g.employee_id, pct[g.id], float(1 if g.weight is None else g.weight)) for g in plain_q if pct[g.id] is not None]
    krs = [(g.employee_id, pct[g.id], float(1 if g.weight is None else g.weight)) for g in kr_q if pct[g.id] is not None]
    return _weighted(plain), _weighted(krs)


def production(db: Session, ids: list[int], start: date, end: date) -> dict[int, dict]:
    """Per person: good pieces, rejects, target (days with a target) and the good pieces on those days."""
    from app.models.shopfloor import ProductionEntry as P
    out: dict = {}
    on_target = case((P.target_per_day > 0, P.quantity), else_=0)
    for r in (db.query(P.employee_id, func.sum(P.quantity), func.sum(P.rejected),
                       func.sum(func.coalesce(P.target_per_day, 0)), func.sum(on_target))
              .filter(P.employee_id.in_(ids), P.date >= start, P.date <= end).group_by(P.employee_id)):
        out[r[0]] = {"good": float(r[1] or 0), "rejected": float(r[2] or 0), "target": float(r[3] or 0),
                     "good_on_target": float(r[4] or 0)}
    return out


def counts(db: Session, ids: list[int], start: date, end: date) -> dict[str, dict[int, int]]:
    """Courses finished, awards won and public praise received in the period."""
    from app.models.feed import Award
    from app.models.learning import CourseAssignment as CA
    from app.models.okr import Feedback
    a, b = datetime.combine(start, datetime.min.time()), datetime.combine(end + timedelta(days=1), datetime.min.time())
    courses = dict(db.query(CA.employee_id, func.count(CA.id))
                   .filter(CA.employee_id.in_(ids), CA.status == "completed", CA.completed_at >= a, CA.completed_at < b)
                   .group_by(CA.employee_id))
    awards = dict(db.query(Award.winner_id, func.count(Award.id))
                  .filter(Award.winner_id.in_(ids), Award.status == "decided", Award.period.in_(_months(start, end)))
                  .group_by(Award.winner_id))
    praise = dict(db.query(Feedback.to_id, func.count(Feedback.id))
                  .filter(Feedback.to_id.in_(ids), Feedback.kind == "praise", Feedback.is_public == True,  # noqa: E712
                          Feedback.created_at >= a, Feedback.created_at < b)
                  .group_by(Feedback.to_id))
    return {"courses": courses, "awards": awards, "praise": praise}


def values(db: Session, emps: list[Employee], start: date, end: date, today: date,
           keys: list[str] | None = None, att: dict | None = None) -> tuple[dict[int, dict], dict[int, dict]]:
    """({employee_id: {measure: value}}, attendance). A measure without data for a person is not in their dict;
    the counts are 0 when there are none."""
    keys = list(keys or MEASURES)
    ids = [e.id for e in emps] or [-1]
    att = att if att is not None else attendance(db, emps, start, end, today)
    out: dict[int, dict] = {e.id: {} for e in emps}
    for e in emps:
        a = att.get(e.id) or {}
        if "present" in keys and a.get("working"):
            out[e.id]["present"] = _r(min(100.0, a["came"] / a["working"] * 100))
        if "punctuality" in keys and a.get("punch_days"):
            out[e.id]["punctuality"] = _r((a["punch_days"] - a["late"]) / a["punch_days"] * 100)
    if {"kpi", "key_results"} & set(keys):
        kpi, kr = goals(db, ids, start, end, today)
        for eid, v in kpi.items():
            if "kpi" in keys:
                out[eid]["kpi"] = _r(v)
        for eid, v in kr.items():
            if "key_results" in keys:
                out[eid]["key_results"] = _r(v)
    if {"output", "quality"} & set(keys):
        for eid, p in production(db, ids, start, end).items():
            if "output" in keys and p["target"] > 0:
                out[eid]["output"] = _r(p["good_on_target"] / p["target"] * 100)
            made = p["good"] + p["rejected"]
            if "quality" in keys and made > 0:
                out[eid]["quality"] = _r(p["good"] / made * 100)
    if set(COUNTS) & set(keys):
        c = counts(db, ids, start, end)
        for k in COUNTS:
            if k in keys:
                for e in emps:
                    out[e.id][k] = int(c[k].get(e.id, 0))
    return out, att
