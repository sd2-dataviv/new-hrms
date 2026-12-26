"""
§74 (§66 phase 8): every stage change of an application, with its time, and the time spent per stage.

  install()       every flush: a new application, or a changed Application.stage (recruit_core.move, the data
                  erase, any other writer), adds an ApplicationStageEvent
  stage_times()   the hiring report "stage-times" (registered in recruit_reports.REPORTS): per stage the
                  applications that left it in the period, average / median / longest days; those still in it;
                  then Selected → Offer Sent → Accepted → Joined. Applications whose early moves predate the history
                  (a `partial` event) are left out of the stage figures and counted.
"""
from __future__ import annotations

import statistics
from datetime import date, datetime, timedelta

from sqlalchemy import event
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import Session

from app.models.recruit import Application
from app.models.workforce import ApplicationStageEvent

ORDER = ("applied", "screening", "hr_review", "shortlisted", "interview", "on_hold")
LABELS = {"applied": "Applied", "screening": "Screening", "hr_review": "Screened", "shortlisted": "Shortlisted",
          "interview": "Interview", "on_hold": "On Hold"}
STEPS = (("selected_to_offer", "Selected → Offer Sent"), ("offer_to_accepted", "Offer Sent → Accepted"),
         ("accepted_to_joined", "Accepted → Joined"))


# ─────────────────────────────────────────────────────────────── the listener

def _before_flush(session: Session, _ctx, _instances) -> None:
    now = datetime.utcnow()
    for o in list(session.new):
        if isinstance(o, Application):
            session.add(ApplicationStageEvent(application=o, vacancy_id=o.vacancy_id, entity_id=o.entity_id,
                                              from_stage=None, to_stage=o.stage or "applied",
                                              at=o.applied_at or now, source="live"))
    for o in list(session.dirty):
        if not isinstance(o, Application) or o in session.deleted:
            continue
        st = sa_inspect(o).attrs
        h = st.stage.history
        if not h.added:
            continue
        old = h.deleted[0] if h.deleted else None
        if old == o.stage:
            continue
        at = o.stage_at if st.stage_at.history.added and o.stage_at else now    # the erase path keeps stage_at
        session.add(ApplicationStageEvent(application_id=o.id, vacancy_id=o.vacancy_id, entity_id=o.entity_id,
                                          from_stage=old, to_stage=o.stage, at=at, source="live"))


def _keep_old(*_args) -> None:
    """Listened with active_history: the stage before a change is known even when it was not loaded."""


_installed = False


def install() -> None:
    global _installed
    if not _installed:
        event.listen(Application.stage, "set", _keep_old, active_history=True)
        event.listen(Session, "before_flush", _before_flush)
        _installed = True


# ─────────────────────────────────────────────────────────────── the report

def _days(a: datetime | date | None, b: datetime | date | None) -> float | None:
    if a is None or b is None:
        return None
    if isinstance(a, date) and not isinstance(a, datetime):
        a = datetime.combine(a, datetime.min.time())
    if isinstance(b, date) and not isinstance(b, datetime):
        b = datetime.combine(b, datetime.min.time())
    return max(0.0, round((b - a).total_seconds() / 86400, 1))


def _stats(xs: list[float]) -> dict:
    return {"count": len(xs), "average": round(statistics.mean(xs), 1) if xs else None,
            "median": round(statistics.median(xs), 1) if xs else None, "longest": max(xs) if xs else None}


def _inside(d: datetime | date | None, frm: date | None, to: date | None) -> bool:
    if d is None:
        return False
    d = d.date() if isinstance(d, datetime) else d
    return (frm is None or d >= frm) and (to is None or d <= to)


def stage_times(db: Session, vacancy_id=None, entity_id=None, frm=None, to=None, now: datetime | None = None) -> dict:
    """Days per hiring stage: applications that left each stage in the period, and those still in it."""
    from app.models.candidate import Candidate, Offer
    from app.services import recruit_reports
    now = now or datetime.utcnow()
    q = db.query(Application)
    if vacancy_id:
        q = q.filter(Application.vacancy_id == vacancy_id)
    if entity_id:
        q = q.filter(Application.entity_id == entity_id)
    apps = q.all()
    ids = [a.id for a in apps]
    evs: dict[int, list[ApplicationStageEvent]] = {}
    for ev in (db.query(ApplicationStageEvent).filter(ApplicationStageEvent.application_id.in_(ids or [0]))
               .order_by(ApplicationStageEvent.application_id, ApplicationStageEvent.at, ApplicationStageEvent.id)):
        evs.setdefault(ev.application_id, []).append(ev)
    cands = recruit_reports._candidates(db, apps)
    offers: dict[int, list] = {}
    if cands:
        for o in (db.query(Offer).execution_options(skip_scope=True)
                  .filter(Offer.candidate_id.in_(list(cands)), Offer.kind == "offer").order_by(Offer.id)):
            offers.setdefault(o.candidate_id, []).append(o)
    vs = recruit_reports._vacancies(db, {a.vacancy_id for a in apps})
    left = {s: [] for s in ORDER}
    still = {s: [] for s in ORDER}
    steps = {k: [] for k, _ in STEPS}
    rows, left_out = [], 0
    for a in apps:
        mine = evs.get(a.id, [])
        partial = any(e.source == "partial" for e in mine)
        per, touched = {}, a.stage in ORDER                       # still in a stage: always listed
        if partial:
            left_out += 1
        else:
            for cur, nxt in zip(mine, mine[1:] + [None]):
                s = cur.to_stage
                if s not in left:
                    continue
                if nxt is None:
                    if a.stage == s:
                        still[s].append(_days(cur.at, now))
                    continue
                d = _days(cur.at, nxt.at)
                per[s] = round(per.get(s, 0.0) + d, 1)
                if _inside(nxt.at, frm, to):
                    left[s].append(d)
                    touched = True
        c: Candidate | None = cands.get(a.candidate_id)
        sel = next((e.at for e in mine if e.to_stage == "selected"), None) or (c.created_at if c else None)
        sent = next((o.sent_at for o in offers.get(c.id, []) if o.sent_at), None) if c else None
        acc = next((o.decided_at for o in offers.get(c.id, []) if o.status == "accepted" and o.decided_at),
                   None) if c else None
        joined = c.joining_date if c is not None and c.status == "hired" else None
        for key, (x, y) in (("selected_to_offer", (sel, sent)), ("offer_to_accepted", (sent, acc)),
                            ("accepted_to_joined", (acc, joined))):
            d = _days(x, y)
            if d is not None and _inside(y, frm, to):
                steps[key].append(d)
                touched = True
        if not touched:
            continue
        v = vs.get(a.vacancy_id)
        rows.append({"application_id": a.id, "vacancy_id": a.vacancy_id, "code": v.code if v else None,
                     "title": v.title if v else None, "stage": a.stage, "partial": partial,
                     **{f"days_{s}": per.get(s) for s in ORDER},
                     "selected_on": sel.date().isoformat() if sel else None,
                     "offer_sent_on": sent.date().isoformat() if sent else None,
                     "accepted_on": acc.date().isoformat() if acc else None,
                     "joined_on": joined.isoformat() if joined else None})
    summary = {"stages": [{"stage": s, "label": LABELS[s], **_stats(left[s]),
                           "still_in": len(still[s]), "still_average": _stats(still[s])["average"]} for s in ORDER],
               "steps": [{"step": k, "label": lbl, **_stats(steps[k])} for k, lbl in STEPS],
               "left_out": left_out}
    return {"rows": rows, "summary": summary}
