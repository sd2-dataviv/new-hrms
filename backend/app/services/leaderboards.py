"""Roadmap 43 C: leaderboards. HR sets a board up (who is in it, the period, the measures with weights, who sees
it, top N); scores come from perf_measures, so leave never lowers one.

Fair by design: on attendance and output boards fewer than MIN_DAYS working days is left out (new joiners count from
joining); each score shows its parts; ties share a rank; no pay data. A closed period is kept as a snapshot, so later
corrections never change its ranks. A person may hide their name: others see "A Colleague" (HR, their manager and
they themselves still see it).

    board_view(db, viewer, board, period_key)   the ranks the viewer may see
    my_ranks(db, viewer)                        "My Rank" on My Dashboard
    save / starters / post_top / give_award     HR
    month_end(db)                               the job: snapshots of closed periods, the top 3 to the feed
"""
from __future__ import annotations

import time
from datetime import date

from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.dependencies import team_member_ids
from app.models.employee import Employee
from app.models.leaderboard import BOARD_KINDS, BOARD_PERIODS, BOARD_VISIBILITY, Leaderboard, LeaderboardSnapshot
from app.models.location import Location
from app.services import location_service
from app.services import perf_measures as pm
from app.services.audit_service import log_action

HIDDEN = "A Colleague"
TEAM_BY = ("department", "site", "line")
STARTERS = {
    "production_stars": {"name": "Production Stars", "description": "Good pieces against the day's target, with few rejects",
                         "measures": [{"key": "output", "weight": 3}, {"key": "quality", "weight": 1}]},
    "goal_achievers": {"name": "Goal Achievers", "description": "KPI and goal achievement, and key results",
                       "measures": [{"key": "kpi", "weight": 2}, {"key": "key_results", "weight": 1}]},
    "always_on_time": {"name": "Always On Time", "description": "In on time, and in on working days",
                       "measures": [{"key": "punctuality", "weight": 2}, {"key": "present", "weight": 1}]},
    "learning_champions": {"name": "Learning Champions", "description": "Courses finished",
                           "measures": [{"key": "courses", "weight": 1}]},
}
_CACHE: dict = {}
CACHE_SECONDS = 300


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def today_of(db: Session, viewer: Employee | None = None) -> date:
    if viewer is None:
        return location_service.now_in(location_service.FALLBACK_TIMEZONE).date()
    return location_service.now_in(location_service.timezone_for(db, viewer)).date()


def is_hr(user: Employee) -> bool:
    return user.role == "admin"


# ───────────────────────────────────────────────────────── who is in it

def _default_site(db: Session) -> Location | None:
    return location_service.default_location(db)


def members(db: Session, board: Leaderboard) -> list[Employee]:
    s = board.scope or {}
    q = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
    if s.get("location_ids"):
        d = _default_site(db)
        ids = [int(i) for i in s["location_ids"]]
        here = Employee.location_id.in_(ids)
        q = q.filter(or_(here, Employee.location_id.is_(None)) if d is not None and d.id in ids else here)
    if s.get("departments"):
        q = q.filter(Employee.department.in_(s["departments"]))
    if s.get("designations"):
        q = q.filter(Employee.designation.in_(s["designations"]))
    if s.get("manager_id"):
        q = q.filter(Employee.reporting_manager_id == int(s["manager_id"]))
    return q.order_by(Employee.name, Employee.id).all()


def _team_of(db: Session, board: Leaderboard, emps: list[Employee]) -> dict[int, tuple[str, str]]:
    """Team boards: each person's team (key, name) by department, site or production line (the line of their
    latest production entry)."""
    if board.team_by == "site":
        d = _default_site(db)
        names = {loc.id: loc.name for loc in db.query(Location)}
        return {e.id: (str(e.location_id or (d.id if d else 0)), names.get(e.location_id or (d.id if d else 0), "No site"))
                for e in emps}
    if board.team_by == "line":
        from app.models.shopfloor import ProductionEntry as P, ProductionLine as L
        latest = dict(db.query(P.employee_id, func.max(P.id)).filter(P.employee_id.in_([e.id for e in emps] or [-1]),
                                                                       P.line_id.isnot(None)).group_by(P.employee_id))
        lines = dict(db.query(P.id, P.line_id).filter(P.id.in_(list(latest.values()) or [-1])))
        names = {ln.id: ln.name for ln in db.query(L)}
        return {e.id: (str(lines[latest[e.id]]), names.get(lines[latest[e.id]], "Line"))
                for e in emps if e.id in latest}
    return {e.id: (e.department, e.department) for e in emps if e.department}


# ───────────────────────────────────────────────────────── scores

def _parts(vals: dict, measures: list[dict], best: dict) -> tuple[float | None, list[dict]]:
    parts, tot, wsum = [], 0.0, 0.0
    for m in measures:
        k, w = m["key"], float(1 if m.get("weight") is None else m["weight"])
        if k not in vals or w <= 0:
            continue
        v = vals[k]
        meta = pm.MEASURES[k]
        if meta["scale"] == "best":
            pts = (v / best[k] * 100) if best.get(k) else 0.0
        else:
            pts = max(0.0, min(100.0, v))
        parts.append({"key": k, "label": meta["label"], "value": v, "unit": meta["unit"], "points": round(pts, 1),
                      "weight": w})
        tot += pts * w
        wsum += w
    if parts and all(p["key"] in pm.COUNTS and not p["value"] for p in parts):
        return None, parts                  # only counts, all 0: nothing to rank yet
    return (round(tot / wsum, 1) if wsum else None), parts


def _rank(rows: list[dict]) -> list[dict]:
    rows.sort(key=lambda r: (-r["score"], r["name"].lower()))
    prev, rank = None, 0
    for i, r in enumerate(rows, 1):
        if r["score"] != prev:
            rank, prev = i, r["score"]
        r["rank"] = rank
    return rows


def compute(db: Session, board: Leaderboard, start: date, end: date, today: date) -> dict:
    """Every eligible member (or team) ranked, with the parts of each score. Names are real here; hiding is
    done when it is shown."""
    emps = members(db, board)
    keys = [m["key"] for m in board.measures or [] if m.get("key") in pm.MEASURES]
    vals, att = pm.values(db, emps, start, end, today, keys)
    days = set(keys) & pm.DAY_MEASURES
    eligible = [e for e in emps if not days or (att.get(e.id) or {}).get("working", 0) >= pm.MIN_DAYS]
    left_out = len(emps) - len(eligible)
    if board.kind == "teams":
        teams: dict = {}
        team_of = _team_of(db, board, eligible)
        for e in eligible:
            if e.id in team_of:
                key, name = team_of[e.id]
                teams.setdefault(key, {"name": name, "ids": []})["ids"].append(e.id)
        tv = {}
        for key, t in teams.items():
            agg = {}
            for k in keys:
                xs = [vals[i][k] for i in t["ids"] if k in vals[i]]
                if xs:
                    agg[k] = round(sum(xs) / len(xs), 1) if k not in pm.COUNTS else round(sum(xs) / len(t["ids"]), 2)
            tv[key] = agg
        best = {k: max((v[k] for v in tv.values() if k in v), default=0) for k in keys}
        rows = []
        for key, t in teams.items():
            score, parts = _parts(tv[key], board.measures, best)
            if score is not None:
                rows.append({"team": key, "name": t["name"], "people": len(t["ids"]), "score": score, "parts": parts})
        return {"rows": _rank(rows), "left_out": left_out}
    best = {k: max((vals[e.id][k] for e in eligible if k in vals[e.id]), default=0) for k in keys}
    sites = {loc.id: loc.name for loc in db.query(Location)}
    d = _default_site(db)
    rows = []
    for e in eligible:
        score, parts = _parts(vals[e.id], board.measures, best)
        if score is None:
            left_out += 1
            continue
        rows.append({"employee_id": e.id, "name": e.name, "department": e.department,
                     "site": sites.get(e.location_id or (d.id if d else None)), "hidden": bool(e.board_hidden),
                     "manager_id": e.reporting_manager_id, "score": score, "parts": parts})
    return {"rows": _rank(rows), "left_out": left_out}


def ranks(db: Session, board: Leaderboard, start: date, end: date, today: date) -> dict:
    """A closed period: its snapshot (made now if missing). The current one: computed, kept 5 minutes."""
    if end < today:
        snap = (db.query(LeaderboardSnapshot)
                .filter(LeaderboardSnapshot.leaderboard_id == board.id, LeaderboardSnapshot.period_start == start).first())
        if snap is None:
            data = compute(db, board, start, end, today)
            snap = LeaderboardSnapshot(leaderboard_id=board.id, period_start=start, period_end=end, rows=data["rows"],
                                       left_out=data["left_out"])
            db.add(snap)
            db.commit()
        return {"rows": snap.rows, "left_out": snap.left_out, "closed": True, "post_id": snap.post_id}
    key = (board.id, start, str(board.updated_at), _goal_mark(db, board))
    hit = _CACHE.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    data = {**compute(db, board, start, end, today), "closed": False, "post_id": None}
    _CACHE[key] = (time.monotonic(), data)
    return data


def _goal_mark(db: Session, board: Leaderboard):
    """The newest goal change, for boards on goals: it shows at once, on every worker."""
    if not {"kpi", "key_results"} & {m.get("key") for m in board.measures or []}:
        return None
    from app.models.goal import Goal
    from app.models.leaderboard import GoalUpdate
    return db.query(func.max(GoalUpdate.id)).scalar(), str(db.query(func.max(Goal.updated_at)).scalar())


def forget(board_id: int | None = None) -> None:
    for k in [k for k in _CACHE if board_id is None or k[0] == board_id]:
        _CACHE.pop(k, None)


# ───────────────────────────────────────────────────────── who sees what

def _manages(db: Session, viewer: Employee) -> set[int]:
    return set(team_member_ids(viewer, db)) if viewer.role in ("manager", "admin") else set()


def can_see(db: Session, viewer: Employee, board: Leaderboard, mine: set[int] | None = None) -> str | None:
    """'all' (HR, or a manager with someone in it), 'member' (in it, members may see it), or None."""
    if is_hr(viewer):
        return "all"
    ids = {e.id for e in members(db, board)}
    if viewer.role == "manager" and (mine if mine is not None else _manages(db, viewer)) & ids:
        return "all"
    if board.visibility == "members" and viewer.id in ids and board.is_active:
        return "member"
    return None


def _shown(row: dict, viewer: Employee, mine: set[int], full: bool) -> dict:
    r = {k: v for k, v in row.items() if k not in ("manager_id", "hidden")}
    eid = row.get("employee_id")
    me = eid == viewer.id
    if eid is not None and row.get("hidden") and not (me or is_hr(viewer) or eid in mine):
        r.update(name=HIDDEN, employee_id=None, department=None, site=None)
    if not (full or me):
        r.pop("parts", None)
    r["me"] = me
    return r


def board_meta(b: Leaderboard) -> dict:
    return {"id": b.id, "name": b.name, "description": b.description, "kind": b.kind, "team_by": b.team_by,
            "scope": b.scope or {}, "period": b.period, "measures": b.measures or [], "visibility": b.visibility,
            "top_n": b.top_n, "post_to_feed": b.post_to_feed, "starter": b.starter, "is_active": b.is_active}


def board_view(db: Session, viewer: Employee, board: Leaderboard, period_key: str | None = None) -> dict:
    mine = _manages(db, viewer)
    how = can_see(db, viewer, board, mine)
    if how is None:
        raise HTTPException(404, "Leaderboard not found")
    today = today_of(db, viewer)
    bounds = pm.parse(board.period, period_key, today)
    if bounds is None:
        raise HTTPException(422, "Choose a month like 2026-11 (or a quarter like 2026-Q4)")
    start, end = bounds
    if start > today:
        raise HTTPException(422, "That period has not started")
    data = ranks(db, board, start, end, today)
    full = how == "all"
    rows = data["rows"] if full else [r for r in data["rows"] if r["rank"] <= board.top_n]
    own = next((r for r in data["rows"] if r.get("employee_id") == viewer.id), None)
    if not full and own is not None and own not in rows:
        rows = [*rows, own]
    return {"board": board_meta(board), "period": pm.key_of(board.period, start), "period_label": pm.label(board.period, start),
            "start": start.isoformat(), "end": end.isoformat(), "closed": data["closed"], "post_id": data["post_id"],
            "full": full, "total": len(data["rows"]), "left_out": data["left_out"],
            "rows": [_shown(r, viewer, mine, full) for r in rows],
            "me": _next(own, data["rows"], board) if own else None,
            "periods": _periods(board, today)}


def _periods(board: Leaderboard, today: date) -> list[dict]:
    out, start = [], pm.period_of(board.period, today)[0]
    for _ in range(6):
        out.append({"key": pm.key_of(board.period, start), "label": pm.label(board.period, start)})
        start = pm.previous(board.period, start)[0]
    return out


def _next(own: dict, rows: list[dict], board: Leaderboard) -> dict:
    """Rank, score, out of, and the next step: points to the top N (or to the place above), and the measure with
    the most room to gain."""
    goal = board.top_n if own["rank"] > board.top_n else own["rank"] - 1
    above = [r for r in rows if r["rank"] <= goal] if goal >= 1 else []
    need = round(above[-1]["score"] - own["score"] + 0.1, 1) if above else 0
    room = max(own.get("parts") or [], key=lambda p: (100 - p["points"]) * p["weight"], default=None)
    return {"rank": own["rank"], "score": own["score"], "of": len(rows), "top_n": board.top_n,
            "in_top": own["rank"] <= board.top_n, "target_rank": goal if above else None, "points_needed": need,
            "focus": room["label"] if room and room["points"] < 100 else None,
            "focus_key": room["key"] if room and room["points"] < 100 else None}


def list_for(db: Session, viewer: Employee) -> list[dict]:
    mine = _manages(db, viewer)
    q = db.query(Leaderboard)
    if not is_hr(viewer):
        q = q.filter(Leaderboard.is_active == True)  # noqa: E712
    out = []
    for b in q.order_by(Leaderboard.is_active.desc(), Leaderboard.name):
        how = can_see(db, viewer, b, mine)
        if how:
            out.append({**board_meta(b), "access": how})
    return out


def my_ranks(db: Session, viewer: Employee) -> list[dict]:
    """My Dashboard: each people board the viewer is ranked on this period."""
    today = today_of(db, viewer)
    out = []
    for b in db.query(Leaderboard).filter(Leaderboard.is_active == True, Leaderboard.kind == "people",  # noqa: E712
                                          Leaderboard.visibility == "members").order_by(Leaderboard.name):
        if viewer.id not in {e.id for e in members(db, b)}:
            continue
        start, end = pm.period_of(b.period, today)
        rows = ranks(db, b, start, end, today)["rows"]
        own = next((r for r in rows if r.get("employee_id") == viewer.id), None)
        out.append({"id": b.id, "name": b.name, "period": pm.key_of(b.period, start), "period_label": pm.label(b.period, start),
                    "me": _next(own, rows, b) if own else None,
                    "parts": own.get("parts") if own else None})
    return out


# ───────────────────────────────────────────────────────── HR: set up

def _clean(db: Session, data: dict) -> dict:
    name = str(data.get("name") or "").strip()
    if not 3 <= len(name) <= 100:
        raise _err("name", "Name the board (3 to 100 characters)")
    desc = (str(data.get("description") or "").strip() or None)
    if desc and len(desc) > 500:
        raise _err("description", "At most 500 characters")
    kind = data.get("kind") or "people"
    if kind not in BOARD_KINDS:
        raise _err("kind", "People or teams")
    team_by = data.get("team_by") if kind == "teams" else None
    if kind == "teams" and team_by not in TEAM_BY:
        raise _err("team_by", "Compare departments, sites or lines")
    period = data.get("period") or "month"
    if period not in BOARD_PERIODS:
        raise _err("period", "A month or a quarter")
    vis = data.get("visibility") or "members"
    if vis not in BOARD_VISIBILITY:
        raise _err("visibility", "Everyone in it, or managers and HR only")
    try:
        top_n = int(data.get("top_n") or 10)
    except (TypeError, ValueError):
        raise _err("top_n", "A whole number")
    if not 3 <= top_n <= 50:
        raise _err("top_n", "Between 3 and 50")
    raw = data.get("measures") or []
    if not isinstance(raw, list) or not raw:
        raise _err("measures", "Choose at least one measure")
    measures, seen = [], set()
    for m in raw[:9]:
        k = (m or {}).get("key")
        if k not in pm.MEASURES:
            raise _err("measures", "Unknown measure")
        if k in seen:
            raise _err("measures", f"{pm.MEASURES[k]['label']} is in twice")
        w = (m or {}).get("weight")
        try:
            w = 1.0 if w is None or w == "" else float(w)
        except (TypeError, ValueError):
            raise _err("measures", "Weights are numbers")
        if not 0 < w <= 10:
            raise _err("measures", "Weights from 1 to 10")
        seen.add(k)
        measures.append({"key": k, "weight": w})
    s = data.get("scope") or {}
    scope = {}
    if s.get("location_ids"):
        ids = {int(i) for i in s["location_ids"] if str(i).isdigit()}
        known = {i for (i,) in db.query(Location.id).filter(Location.id.in_(ids or [-1]))}
        if ids - known:
            raise _err("scope", "Unknown site")
        scope["location_ids"] = sorted(ids)
    for k in ("departments", "designations"):
        vals = sorted({str(v).strip()[:100] for v in (s.get(k) or []) if str(v).strip()})
        if len(vals) > 30:
            raise _err("scope", "At most 30")
        if vals:
            scope[k] = vals
    if s.get("manager_id"):
        mgr = db.get(Employee, int(s["manager_id"])) if str(s["manager_id"]).isdigit() else None
        if mgr is None or not mgr.is_active:
            raise _err("scope", "Choose an active manager")
        scope["manager_id"] = mgr.id
    return {"name": name, "description": desc, "kind": kind, "team_by": team_by, "period": period,
            "visibility": vis, "top_n": top_n, "measures": measures, "scope": scope,
            "post_to_feed": bool(data.get("post_to_feed"))}


def save(db: Session, hr: Employee, data: dict, board: Leaderboard | None = None, request=None) -> Leaderboard:
    clean = _clean(db, data)
    new = board is None
    if new:
        board = Leaderboard(created_by=hr.id, starter=None)
        db.add(board)
    for k, v in clean.items():
        setattr(board, k, v)
    if "is_active" in data and not new:
        board.is_active = bool(data["is_active"])
    db.commit()
    db.refresh(board)
    forget(board.id)
    log_action(db, "leaderboard_created" if new else "leaderboard_changed", hr.id,
               {"leaderboard_id": board.id, "name": board.name}, request=request, resource_type="leaderboard",
               resource_id=board.id)
    return board


def starters(db: Session, hr: Employee, request=None) -> list[Leaderboard]:
    have = {s for (s,) in db.query(Leaderboard.starter).filter(Leaderboard.starter.isnot(None))}
    made = []
    for key, s in STARTERS.items():
        if key in have:
            continue
        b = Leaderboard(name=s["name"], description=s["description"], kind="people", period="month", scope={},
                        measures=s["measures"], visibility="members", top_n=10, starter=key, created_by=hr.id)
        db.add(b)
        made.append(b)
    db.commit()
    if made:
        log_action(db, "leaderboard_starters_added", hr.id, {"names": [b.name for b in made]}, request=request,
                   resource_type="leaderboard")
    return made


def _top_text(board: Leaderboard, rows: list[dict], label: str) -> str:
    medals = ("🥇", "🥈", "🥉")
    top = [r for r in rows if r["rank"] <= 3][:5]
    names = [f"{medals[min(r['rank'], 3) - 1]} {HIDDEN if r.get('hidden') else r['name']}" for r in top]
    return f"{board.name}, {label}: " + ", ".join(names) + ". Well done!"


def post_top(db: Session, hr: Employee | None, board: Leaderboard, period_key: str, request=None) -> int:
    """The top 3 of a closed period to the feed (once)."""
    from app.services import feed
    today = today_of(db, hr)
    bounds = pm.parse(board.period, period_key, today)
    if bounds is None:
        raise HTTPException(422, "Choose a month like 2026-11 (or a quarter like 2026-Q4)")
    start, end = bounds
    if end >= today:
        raise HTTPException(409, "Post a period once it has ended")
    if board.visibility != "members":
        raise HTTPException(409, "This board is for managers and HR only")
    ranks(db, board, start, end, today)
    snap = (db.query(LeaderboardSnapshot)
            .filter(LeaderboardSnapshot.leaderboard_id == board.id, LeaderboardSnapshot.period_start == start).one())
    if snap.post_id:
        return snap.post_id
    if not snap.rows:
        raise HTTPException(409, "Nobody was ranked in that period")
    label = pm.label(board.period, start)
    sites = (board.scope or {}).get("location_ids")
    p = feed.create_post(db, hr, "announcement", _top_text(board, snap.rows, label),
                         {"location_ids": sites} if sites else None,
                         {"leaderboard_id": board.id, "period": pm.key_of(board.period, start)},
                         title=f"{board.name} · {label}", dedupe_key=f"board:{board.id}:{start.isoformat()}", commit=False)
    snap.post_id = p.id
    db.commit()
    log_action(db, "leaderboard_posted", hr.id if hr else None, {"leaderboard_id": board.id, "post_id": p.id,
                                                                  "period": pm.key_of(board.period, start)},
               request=request, resource_type="leaderboard", resource_id=board.id)
    return p.id


def give_award(db: Session, hr: Employee, board: Leaderboard, period_key: str | None, employee_id: int,
               citation: str | None, request=None):
    """HR gives an award straight from a board: an award named after the board, at the person's site, for the
    period's last month, won by them (certificate and feed post as for any award)."""
    from app.models.feed import Award, AwardNomination
    from app.services import feed
    today = today_of(db, hr)
    bounds = pm.parse(board.period, period_key, today)
    if bounds is None:
        raise HTTPException(422, "Choose a month like 2026-11 (or a quarter like 2026-Q4)")
    start, end = bounds
    rows = ranks(db, board, start, end, today)["rows"]
    row = next((r for r in rows if r.get("employee_id") == employee_id), None)
    if row is None:
        raise _err("employee_id", "Choose someone ranked on this board")
    emp = db.get(Employee, employee_id)
    d = _default_site(db)
    site = emp.location_id or (d.id if d else None)
    why = (str(citation or "").strip() or f"Rank {row['rank']} on {board.name}, {pm.label(board.period, start)}")
    if not is_hr(hr):
        raise HTTPException(403, "Only HR gives awards")
    if site is None:
        raise _err("employee_id", "They have no site")
    month = end.strftime("%Y-%m")
    if db.query(Award.id).filter(Award.location_id == site, Award.period == month, Award.status != "cancelled",
                                 func.lower(Award.name) == board.name.lower()).first():
        raise HTTPException(409, f"{board.name} for {pm.label('month', end)} at this site is already given")
    a = Award(name=board.name[:100], location_id=site, period=month, status="open", created_by=hr.id)
    db.add(a)
    db.flush()
    db.add(AwardNomination(award_id=a.id, nominee_id=emp.id, nominated_by=hr.id, reason=why[:1000]))
    db.commit()
    return feed.pick_winner(db, hr, a.id, emp.id, why, request)


# ───────────────────────────────────────────────────────── the job

def month_end(db: Session) -> dict:
    """Daily, early: each active board's last closed period gets its snapshot, and its top 3 goes to the feed
    when HR switched that on. Both happen once."""
    today = today_of(db)
    made = posted = 0
    for b in db.query(Leaderboard).filter(Leaderboard.is_active == True):  # noqa: E712
        start, end = pm.previous(b.period, today)
        snap = (db.query(LeaderboardSnapshot).filter(LeaderboardSnapshot.leaderboard_id == b.id,
                                                     LeaderboardSnapshot.period_start == start).first())
        want_post = b.post_to_feed and b.visibility == "members"
        if snap is not None and (snap.post_id or not want_post):
            continue
        try:
            data = ranks(db, b, start, end, today)
            made += snap is None
            if want_post and data["rows"] and not data["post_id"]:
                post_top(db, None, b, pm.key_of(b.period, start))
                posted += 1
        except Exception as e:  # noqa: BLE001
            db.rollback()
            print(f"[SCHEDULER] Leaderboard {b.id} month end failed: {e}")
    return {"snapshots": made, "posted": posted}
