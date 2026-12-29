"""
Roadmap 29 G: hiring reports. Each returns {"rows": [...], "summary": {...}}; csv(rows) for ?format=csv.

  funnel          applied → screened → interviewed → selected → joined, with the drop-off between steps
  time_to_hire    days from applying to selected, and to joining
  sources         applicants, interviewed, selected, joiners per channel
  cost            posting spend + agency fees per vacancy, and per joiner
  interviewers    interviews per interviewer, scorecards submitted, on time / late / missing
  offers          offers made from applications: accepted / declined / expired, the acceptance rate

"Joined" is the Candidate made from the application (Application.candidate_id) once Day 1 hired them
(Candidate.status "hired", Candidate.joining_date). Filters: vacancy, entity, from / to on the applying date
(interviews: on their date). The HR's org scope applies to every query.
"""
from __future__ import annotations

import csv
import io
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.models.candidate import Candidate, Offer
from app.models.recruit import Application, ChannelPost, Interview, Scorecard, Vacancy

STEPS = ("applied", "screened", "interviewed", "selected", "joined")
LATE_HOURS = 24
OFFERED = ("offered", "accepted", "declined", "expired", "preboarding", "ready", "hired")
ACCEPTED = ("accepted", "preboarding", "ready", "hired")


def _apps(db: Session, vacancy_id=None, entity_id=None, frm: date | None = None, to: date | None = None):
    q = db.query(Application)
    if vacancy_id:
        q = q.filter(Application.vacancy_id == vacancy_id)
    if entity_id:
        q = q.filter(Application.entity_id == entity_id)
    if frm:
        q = q.filter(Application.applied_at >= datetime.combine(frm, datetime.min.time()))
    if to:
        q = q.filter(Application.applied_at < datetime.combine(to + timedelta(days=1), datetime.min.time()))
    return q.all()


def _candidates(db: Session, apps) -> dict[int, Candidate]:
    ids = {a.candidate_id for a in apps if a.candidate_id}
    if not ids:
        return {}
    return {c.id: c for c in db.query(Candidate).execution_options(skip_scope=True).filter(Candidate.id.in_(ids))}


def _interviewed(db: Session, apps) -> set[int]:
    ids = [a.id for a in apps]
    if not ids:
        return set()
    return {i for (i,) in db.query(Interview.application_id).filter(Interview.application_id.in_(ids),
                                                                   Interview.status == "done")}


def _level(a: Application, interviewed: set[int], cands: dict) -> int:
    """How far an application got (0 applied … 4 joined); each step implies the ones before."""
    c = cands.get(a.candidate_id)
    if c is not None and c.status == "hired":
        return 4
    if a.stage == "selected" or a.candidate_id:
        return 3
    if a.id in interviewed:
        return 2
    if a.screening in ("passed", "needs_hr") or a.stage in ("hr_review", "shortlisted", "interview"):
        return 1
    return 0


def named_posts(db: Session, apps) -> dict[int, str]:
    """§80 D1: the named channel (a newspaper, the intranet) of each application that came through one."""
    ids = {a.channel_post_id for a in apps if a.channel_post_id}
    if not ids:
        return {}
    return dict(db.query(ChannelPost.id, ChannelPost.channel_name)
                .filter(ChannelPost.id.in_(ids), ChannelPost.channel_name != "").all())


def source_of(a: Application, names: dict[int, str]) -> str:
    return names.get(a.channel_post_id) or a.source or "other"


def _vacancies(db: Session, ids) -> dict[int, Vacancy]:
    ids = set(ids)
    return {v.id: v for v in db.query(Vacancy).filter(Vacancy.id.in_(ids))} if ids else {}


def _pct(a: int, b: int) -> float | None:
    return round(100 * a / b, 1) if b else None


def _funnel_counts(levels: list[int]) -> list[dict]:
    rows = []
    for i, step in enumerate(STEPS):
        n = sum(1 for lv in levels if lv >= i)
        prev = rows[-1]["count"] if rows else None
        rows.append({"step": step, "count": n, "of_applied": _pct(n, len(levels)),
                     "drop_off": (_pct(prev - n, prev) if prev else None) if i else None})
    return rows


def funnel(db: Session, vacancy_id=None, entity_id=None, frm=None, to=None) -> dict:
    apps = _apps(db, vacancy_id, entity_id, frm, to)
    cands, done = _candidates(db, apps), _interviewed(db, apps)
    levels = {a.id: _level(a, done, cands) for a in apps}
    steps = _funnel_counts(list(levels.values()))
    by_v = defaultdict(list)
    for a in apps:
        by_v[a.vacancy_id].append(levels[a.id])
    vs = _vacancies(db, by_v)
    rows = []
    for vid, lv in sorted(by_v.items()):
        r = {"vacancy_id": vid, "code": vs[vid].code if vid in vs else None, "title": vs[vid].title if vid in vs else None}
        for s in _funnel_counts(lv):
            r[s["step"]] = s["count"]
        rows.append(r)
    stages = defaultdict(int)
    for a in apps:
        stages[a.stage] += 1
    rejected_at = defaultdict(int)                       # where the "no"s came from
    for a in apps:
        if a.stage in ("rejected", "withdrawn"):
            rejected_at[STEPS[levels[a.id]]] += 1
    return {"rows": rows, "summary": {"steps": steps, "stages": dict(stages), "dropped_after": dict(rejected_at),
                                      "applications": len(apps)}}


def _days(a: datetime | date | None, b: datetime | date | None) -> int | None:
    if a is None or b is None:
        return None
    a = a.date() if isinstance(a, datetime) else a
    b = b.date() if isinstance(b, datetime) else b
    return (b - a).days


def _stats(xs: list[int]) -> dict:
    return {"count": len(xs), "average": round(statistics.mean(xs), 1) if xs else None,
            "median": statistics.median(xs) if xs else None, "min": min(xs) if xs else None,
            "max": max(xs) if xs else None}


def time_to_hire(db: Session, vacancy_id=None, entity_id=None, frm=None, to=None) -> dict:
    apps = [a for a in _apps(db, vacancy_id, entity_id, frm, to) if a.stage == "selected" or a.candidate_id]
    cands = _candidates(db, apps)
    vs = _vacancies(db, {a.vacancy_id for a in apps})
    rows, sel, join = [], [], []
    for a in apps:
        c = cands.get(a.candidate_id)
        selected_at = c.created_at if c is not None else a.stage_at
        d_sel = _days(a.applied_at, selected_at)
        d_join = _days(a.applied_at, c.joining_date) if c is not None and c.status == "hired" else None
        if d_sel is not None:
            sel.append(d_sel)
        if d_join is not None:
            join.append(d_join)
        v = vs.get(a.vacancy_id)
        rows.append({"application_id": a.id, "vacancy_id": a.vacancy_id, "code": v.code if v else None,
                     "title": v.title if v else None, "source": a.source,
                     "applied_on": a.applied_at.date().isoformat(), "selected_on": selected_at.date().isoformat()
                     if selected_at else None, "joined_on": c.joining_date.isoformat()
                     if c is not None and c.status == "hired" and c.joining_date else None,
                     "days_to_select": d_sel, "days_to_join": d_join})
    return {"rows": rows, "summary": {"to_selected": _stats(sel), "to_joined": _stats(join)}}


def sources(db: Session, vacancy_id=None, entity_id=None, frm=None, to=None) -> dict:
    apps = _apps(db, vacancy_id, entity_id, frm, to)
    cands, done = _candidates(db, apps), _interviewed(db, apps)
    agg = defaultdict(lambda: {"applicants": 0, "screened": 0, "interviewed": 0, "selected": 0, "joined": 0})
    names = named_posts(db, apps)
    for a in apps:
        lv = _level(a, done, cands)
        s = agg[source_of(a, names)]
        s["applicants"] += 1
        for i, k in enumerate(("screened", "interviewed", "selected", "joined"), start=1):
            s[k] += int(lv >= i)
    rows = [{"source": k, **v, "join_rate": _pct(v["joined"], v["applicants"])}
            for k, v in sorted(agg.items(), key=lambda kv: (-kv[1]["joined"], -kv[1]["applicants"]))]
    return {"rows": rows, "summary": {"applications": len(apps), "joined": sum(r["joined"] for r in rows)}}


def cost(db: Session, vacancy_id=None, entity_id=None, frm=None, to=None) -> dict:
    """Posting spend (ChannelPost.cost) + agency fees (the fee on the vacancy's agency link, per joiner from
    that agency), per vacancy and per joiner. Amounts are in each vacancy's currency."""
    from app.models.recruit import Applicant
    from app.services.recruit_channels import agency_fee
    apps = _apps(db, vacancy_id, entity_id, frm, to)
    cands = _candidates(db, apps)
    q = db.query(ChannelPost)
    if vacancy_id:
        q = q.filter(ChannelPost.vacancy_id == vacancy_id)
    if entity_id:
        q = q.filter(ChannelPost.entity_id == entity_id)
    if frm:
        q = q.filter(ChannelPost.created_at >= datetime.combine(frm, datetime.min.time()))
    if to:
        q = q.filter(ChannelPost.created_at < datetime.combine(to + timedelta(days=1), datetime.min.time()))
    posts = q.all()
    vids = {p.vacancy_id for p in posts} | {a.vacancy_id for a in apps}
    vs = _vacancies(db, vids)
    per = {vid: {"posting": 0.0, "agency": 0.0, "joined": 0, "selected": 0, "by_channel": defaultdict(float)}
           for vid in vids}
    for p in posts:
        if p.cost:
            per[p.vacancy_id]["posting"] += float(p.cost)
            per[p.vacancy_id]["by_channel"][p.channel_name or p.channel] += float(p.cost)
    for a in apps:
        c = cands.get(a.candidate_id)
        if not (a.stage == "selected" or a.candidate_id):
            continue
        per[a.vacancy_id]["selected"] += 1
        hired = c is not None and c.status == "hired"
        per[a.vacancy_id]["joined"] += int(hired)
        if a.source == "agency" and hired:
            ap = db.get(Applicant, a.applicant_id)
            fee = agency_fee(db, a.vacancy_id, ap.agency_id if ap else None)
            if fee:
                per[a.vacancy_id]["agency"] += float(fee)
    rows = []
    for vid, x in sorted(per.items()):
        v = vs.get(vid)
        total = x["posting"] + x["agency"]
        rows.append({"vacancy_id": vid, "code": v.code if v else None, "title": v.title if v else None,
                     "currency": v.currency if v else None, "posting_cost": round(x["posting"], 2),
                     "agency_fees": round(x["agency"], 2), "total_cost": round(total, 2), "selected": x["selected"],
                     "joined": x["joined"], "cost_per_hire": round(total / x["joined"], 2) if x["joined"] else None,
                     "by_channel": {k: round(val, 2) for k, val in x["by_channel"].items()}})
    by_cur = defaultdict(lambda: {"total_cost": 0.0, "joined": 0})
    for r in rows:
        b = by_cur[r["currency"] or "-"]
        b["total_cost"] += r["total_cost"]
        b["joined"] += r["joined"]
    summary = {cur: {"total_cost": round(b["total_cost"], 2), "joined": b["joined"],
                     "cost_per_hire": round(b["total_cost"] / b["joined"], 2) if b["joined"] else None}
               for cur, b in by_cur.items()}
    return {"rows": rows, "summary": {"by_currency": summary}}


def interviewers(db: Session, vacancy_id=None, entity_id=None, frm=None, to=None, now: datetime | None = None) -> dict:
    from app.models.employee import Employee
    now = now or datetime.utcnow()
    q = db.query(Interview)
    if vacancy_id:
        q = q.join(Application, Application.id == Interview.application_id).filter(Application.vacancy_id == vacancy_id)
    if entity_id:
        q = q.filter(Interview.entity_id == entity_id)
    if frm:
        q = q.filter(Interview.starts_at >= datetime.combine(frm, datetime.min.time()))
    if to:
        q = q.filter(Interview.starts_at < datetime.combine(to + timedelta(days=1), datetime.min.time()))
    ivs = q.all()
    cards = {}
    if ivs:
        for s in db.query(Scorecard).filter(Scorecard.interview_id.in_([i.id for i in ivs])):
            cards[(s.interview_id, s.interviewer_id)] = s
    agg = defaultdict(lambda: {"interviews": 0, "done": 0, "upcoming": 0, "no_show": 0, "cancelled": 0,
                               "scorecards": 0, "on_time": 0, "late": 0, "missing": 0, "minutes": 0})
    for i in ivs:
        ends = i.starts_at + timedelta(minutes=i.minutes or 0)
        for who in i.interviewer_ids or []:
            try:
                who = int(who)
            except (TypeError, ValueError):
                continue
            x = agg[who]
            x["interviews"] += 1
            if i.status == "scheduled":
                x["upcoming"] += int(i.starts_at > now)
            elif i.status in ("done", "no_show", "cancelled"):
                x[i.status] += 1
            if i.status == "done":
                x["minutes"] += i.minutes or 0
                s = cards.get((i.id, who))
                if s is not None and s.submitted_at:
                    x["scorecards"] += 1
                    x["on_time" if s.submitted_at <= ends + timedelta(hours=LATE_HOURS) else "late"] += 1
                elif now > ends + timedelta(hours=LATE_HOURS):
                    x["missing"] += 1
    names = {}
    if agg:
        names = {e.id: e.name for e in db.query(Employee).execution_options(skip_scope=True)
                 .filter(Employee.id.in_(list(agg)))}
    rows = [{"interviewer_id": k, "name": names.get(k), **v,
             "on_time_rate": _pct(v["on_time"], v["on_time"] + v["late"] + v["missing"])}
            for k, v in sorted(agg.items(), key=lambda kv: -kv[1]["interviews"])]
    return {"rows": rows, "summary": {"interviews": len(ivs), "interviewers": len(rows),
                                      "late_after_hours": LATE_HOURS}}


def offers(db: Session, vacancy_id=None, entity_id=None, frm=None, to=None) -> dict:
    apps = [a for a in _apps(db, vacancy_id, entity_id, frm, to) if a.candidate_id]
    cands = _candidates(db, apps)
    off_by_c = defaultdict(list)
    if cands:
        for o in db.query(Offer).filter(Offer.candidate_id.in_(list(cands)), Offer.kind == "offer"):
            off_by_c[o.candidate_id].append(o.status)
    vs = _vacancies(db, {a.vacancy_id for a in apps})
    per = defaultdict(lambda: {"selected": 0, "offered": 0, "accepted": 0, "declined": 0, "expired": 0,
                               "waiting": 0, "joined": 0, "dropped": 0})
    for a in apps:
        c = cands.get(a.candidate_id)
        if c is None:
            continue
        x = per[a.vacancy_id]
        x["selected"] += 1
        st, offs = c.status, off_by_c.get(c.id, [])
        offered = st in OFFERED or any(s in ("sent", "accepted", "declined", "expired") for s in offs)
        x["offered"] += int(offered)
        if st in ACCEPTED or "accepted" in offs:
            x["accepted"] += 1
        elif st == "declined" or "declined" in offs:
            x["declined"] += 1
        elif st == "expired" or "expired" in offs:
            x["expired"] += 1
        elif offered:
            x["waiting"] += 1
        x["joined"] += int(st == "hired")
        x["dropped"] += int(st == "dropped")
    rows = []
    for vid, x in sorted(per.items()):
        v = vs.get(vid)
        decided = x["accepted"] + x["declined"] + x["expired"]
        rows.append({"vacancy_id": vid, "code": v.code if v else None, "title": v.title if v else None, **x,
                     "acceptance_rate": _pct(x["accepted"], decided)})
    tot = {k: sum(r[k] for r in rows) for k in ("selected", "offered", "accepted", "declined", "expired", "waiting",
                                                 "joined", "dropped")}
    tot["acceptance_rate"] = _pct(tot["accepted"], tot["accepted"] + tot["declined"] + tot["expired"])
    return {"rows": rows, "summary": tot}


REPORTS = {"funnel": funnel, "time-to-hire": time_to_hire, "sources": sources, "cost": cost,
           "interviewers": interviewers, "offers": offers}
from app.services.recruit_stage_history import stage_times  # noqa: E402  §74: days per stage
REPORTS["stage-times"] = stage_times


_V = ["vacancy_id", "code", "title"]
COLUMNS = {   # the header of an empty report
    "funnel": _V + list(STEPS),
    "time-to-hire": ["application_id", *_V, "source", "applied_on", "selected_on", "joined_on", "days_to_select",
                     "days_to_join"],
    "sources": ["source", "applicants", "screened", "interviewed", "selected", "joined", "join_rate"],
    "cost": _V + ["currency", "posting_cost", "agency_fees", "total_cost", "selected", "joined", "cost_per_hire",
                  "by_channel"],
    "interviewers": ["interviewer_id", "name", "interviews", "done", "upcoming", "no_show", "cancelled", "scorecards",
                     "on_time", "late", "missing", "minutes", "on_time_rate"],
    "offers": _V + ["selected", "offered", "accepted", "declined", "expired", "waiting", "joined", "dropped",
                    "acceptance_rate"],
}
COLUMNS["stage-times"] = ["application_id", *_V, "stage", "partial",                       # §74
                          *(f"days_{s}" for s in ("applied", "screening", "hr_review", "shortlisted", "interview",
                                                  "on_hold")), "selected_on", "offer_sent_on", "accepted_on", "joined_on"]
from app.services.recruit_campaigns import COLUMNS as _CAMPAIGN_COLUMNS, report as _by_campaign  # noqa: E402  §78 K
REPORTS["campaigns"] = _by_campaign
COLUMNS["campaigns"] = _CAMPAIGN_COLUMNS


def csv_of(rows: list[dict], name: str | None = None) -> str:
    buf = io.StringIO()
    cols: list[str] = [] if rows else list(COLUMNS.get(name, []))
    for r in rows:
        cols += [k for k in r if k not in cols]
    w = csv.writer(buf)
    w.writerow(cols)
    for r in rows:
        w.writerow([_cell(r.get(c)) for c in cols])
    return buf.getvalue()


def _cell(v):
    if isinstance(v, dict):
        return "; ".join(f"{k}: {x}" for k, x in v.items())
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@") and not _number(s) else s     # no formulas in Excel


def _number(s: str) -> bool:
    try:
        float(s)
        return True
    except ValueError:
        return False
