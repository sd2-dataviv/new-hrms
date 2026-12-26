"""
§75 (§66 phase 9): up to 5 recommended courses for a person, each with its reasons. Only what the person may see:
their designation and department, their own open development / training goals and the goals of a PIP they can see
(not one waiting for HR), and what people in the same role passed. Never review ratings (owner, 2026-12-25).

  clean(recommend)          a course's Recommend For: designations, department ids, keywords
  for_employee(db, e)       [{course_id, title, category, est_minutes, lms, reasons: [{kind, value}]}]
  start / hide              start a recommended course (no due date, no reminders) / "Not Interested"
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.employee import Employee
from app.models.learning import OPEN, Course, CourseAssignment
from app.models.learning_nudges import LearningRecHide

LIMIT = 5
PEERS = 3
SCORES = {"role": 40, "goal": 35, "department": 25, "peers": 10}
STOP = {"the", "and", "for", "with", "your", "you", "our", "how", "what", "from", "into", "this", "that", "about",
        "course", "training", "basic", "basics", "intro", "introduction", "level", "part", "module", "skills", "skill",
        "better", "improve", "learn", "learning", "more", "new", "using", "use", "work", "will", "have", "need"}
WORD = re.compile(r"\w+", re.UNICODE)


def _words(text: str | None) -> set[str]:
    return {w for w in WORD.findall((text or "").lower()) if len(w) >= 3 and w not in STOP and not w.isdigit()}


def clean(v) -> dict:
    v = v if isinstance(v, dict) else {}
    seen, des = set(), []
    for x in v.get("designations") or []:
        s = str(x).strip()[:100]
        if s and s.lower() not in seen:
            seen.add(s.lower())
            des.append(s)
    des = sorted(des, key=str.lower)[:50]
    deps = set()
    for x in v.get("department_ids") or []:
        try:
            deps.add(int(x))
        except (TypeError, ValueError):
            continue
    kws = sorted({str(x).strip().lower()[:40] for x in v.get("keywords") or [] if str(x).strip()})[:30]
    return {"designations": des, "department_ids": sorted(deps)[:100], "keywords": kws}


def _goals(db: Session, e: Employee) -> list[tuple[str, set[str]]]:
    """The person's open development / training goals and the goals of a PIP they can see."""
    from app.models.goal import Goal
    from app.models.performance import Pip
    from app.services.performance import PIP_OPEN
    out = []
    for g in db.query(Goal).filter(Goal.employee_id == e.id, Goal.status == "active",
                                   Goal.category.in_(("development", "training"))):
        out.append((g.title, _words(f"{g.title} {g.description or ''}")))
    for p in db.query(Pip).filter(Pip.employee_id == e.id, Pip.status.in_(PIP_OPEN), Pip.status != "pending_hr"):
        for g in p.goals or []:
            text = str((g or {}).get("text") or "") if isinstance(g, dict) else str(g or "")
            if text.strip():
                out.append((text.strip()[:200], _words(text)))
    return out


def _taken(db: Session, e: Employee, today: date) -> set[int]:
    """Courses the person has open or validly passed."""
    out = set()
    for cid, status, valid in db.query(CourseAssignment.course_id, CourseAssignment.status,
                                       CourseAssignment.valid_until).filter(CourseAssignment.employee_id == e.id):
        if status in OPEN or (status == "passed" and (valid is None or valid >= today)):
            out.add(cid)
    return out


def _peers(db: Session, e: Employee, today: date) -> dict[int, int]:
    """{course id: people with the same designation who passed it in the last 12 months}."""
    des = (e.designation or "").strip().lower()
    if not des:
        return {}
    since = datetime.combine(today - timedelta(days=365), datetime.min.time())
    rows = (db.query(CourseAssignment.course_id, func.count(func.distinct(CourseAssignment.employee_id)))
            .join(Employee, Employee.id == CourseAssignment.employee_id)
            .filter(func.lower(Employee.designation) == des, Employee.id != e.id,
                    CourseAssignment.status.in_(("passed", "expired")), CourseAssignment.completed_at >= since)
            .group_by(CourseAssignment.course_id).all())
    return {cid: n for cid, n in rows}


def for_employee(db: Session, e: Employee, limit: int = LIMIT, today: date | None = None) -> list[dict]:
    from app.services import learning, lms
    today = today or date.today()
    lang = learning.lang_of(e)
    hidden = {cid for (cid,) in db.query(LearningRecHide.course_id).filter(LearningRecHide.employee_id == e.id)}
    taken = _taken(db, e, today)
    goals = _goals(db, e)
    peers = _peers(db, e, today)
    des = (e.designation or "").strip().lower()
    dept = None
    if e.department_id:
        from app.models.department import Department
        d = db.get(Department, e.department_id)
        dept = d.name if d is not None else None
    scored = []
    for c in db.query(Course).filter(Course.is_active == True, Course.mandatory == False):  # noqa: E712
        if c.id in hidden or c.id in taken:
            continue
        rec = c.recommend or {}
        reasons, score = [], 0
        if des and des in {x.lower() for x in rec.get("designations") or []}:
            reasons.append({"kind": "role", "value": e.designation})
            score += SCORES["role"]
        if e.department_id and e.department_id in (rec.get("department_ids") or []):
            reasons.append({"kind": "department", "value": dept or ""})
            score += SCORES["department"]
        keys = {k.lower() for k in rec.get("keywords") or []}
        title_words = _words(c.title)
        for text, words in goals:
            if words & keys or len(words & title_words) >= 2 or (len(words) == 1 and words <= title_words):
                reasons.append({"kind": "goal", "value": text})
                score += SCORES["goal"]
                break
        if peers.get(c.id, 0) >= PEERS:
            reasons.append({"kind": "peers", "value": peers[c.id]})
            score += SCORES["peers"]
        if score:
            scored.append((-score, c.title.lower(), c, reasons))
    scored.sort(key=lambda x: (x[0], x[1]))
    links = lms.links_for(db, {c.id for _, _, c, _ in scored[:limit]})
    return [{"course_id": c.id, "title": learning._tr(c, "title", lang) or c.title, "category": c.category,
             "est_minutes": c.est_minutes, "lms": links.get(c.id), "reasons": reasons}
            for _, _, c, reasons in scored[:limit]]


def start(db: Session, user: Employee, course_id: int, request=None) -> dict:
    """Only a course recommended to the person now: an assignment of their own (no due date, no reminders)."""
    from app.services import learning
    if course_id not in {r["course_id"] for r in for_employee(db, user)}:
        raise AppError(409, "This course is not one of your recommendations", "not_recommended")
    c = db.get(Course, course_id)
    a = learning._new_assignment(db, c, user, None, "self")
    db.commit()
    learning._audit(db, "course_started_self", user.id, {"course": c.title}, request=request, rid=c.id)
    return learning.assignment_row(a, learning.lang_of(user))


def hide(db: Session, user: Employee, course_id: int) -> dict:
    if db.get(Course, course_id) is None:
        raise AppError(404, "Course not found", "not_found")
    if db.query(LearningRecHide.id).filter(LearningRecHide.employee_id == user.id,
                                           LearningRecHide.course_id == course_id).first() is None:
        db.add(LearningRecHide(employee_id=user.id, course_id=course_id))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    return {"course_id": course_id, "hidden": True}
