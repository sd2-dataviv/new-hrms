"""
Phase 15 B: performance review cycles.

  templates          two ready-made (staff 60 / 40 goals / competencies with questions and peer feedback;
                     shop floor 0 / 100, competency-only), editable by HR
  save_cycle         HR sets a cycle up (draft): the period, the templates, who is in it, the due dates
  participants       active people matching the filters, joined on or before the cut-off; on probation or serving
                     notice (status "notice" or an open exit case) left out
  launch             a form for each, the person (and their manager) told in the app and on WhatsApp (if opted in)
  self review        the person rates their competencies (and goals) and answers the questions; a data panel shows
                     the facts of the period (attendance, overtime, goals, production, safety, skills)
  peers              the person nominates up to 5, the manager approves, the peers answer from their Inbox. The person
                     sees the answers grouped and without names, after the release, once 3 or more answered (not who
                     answered); the manager sees names
  manager review     ratings, comments, the potential; the overall score from the weights; a proposed rating.
                     An AI draft of the comment from the data (the manager edits it)
  calibration        HR (and department heads, for their departments) move a rating or potential with a reason;
                     each change is kept and audited; a 9-box and the distribution against a guideline (a warning only)
  release            each person sees their final rating and the manager's comments, then acknowledges it;
                     "I disagree" opens a helpdesk ticket to HR
  PIPs               the manager starts one, HR approves; check-ins every 2 weeks; the outcome is the manager's,
                     approved by HR; "not successful" only OFFERS to open an exit case
  run_daily          reminders 3 days before, on the day and weekly after; overdue manager reviews go to the
                     manager's manager (each once: approval_reminders)
  final_ratings      {employee id: final rating} of a released cycle (15 D's merit matrix)
  approval stages    §78: a template's stages (up to 3) run after the manager's review, copied onto the form when it
                     is sent; each approval moves it on, the last makes it ready; a return sends it back to the manager
                     and the stages start again on the next send. Nobody found (or only the person or the writer):
                     HR covering the person. HR may step in on the current stage
  versions           §78: every save and send of the self answers and the manager's review is kept; a draft by the
                     same person within 10 minutes replaces their last draft. HR sees both parts, each author theirs
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.models.employee import Employee
from app.models.performance import (DEFAULT_GUIDELINE, MAX_PEERS, MAX_STAGES, MIN_PEERS_SHOWN, PIP_LENGTHS,
                                    PIP_OUTCOMES, PIP_PROGRESS, POTENTIALS, SCALE_5, STAGE_WHO, VERSION_PARTS,
                                    WORKER_TYPES, CalibrationChange, PeerRequest, Pip, ReviewCycle, ReviewForm,
                                    ReviewFormVersion, ReviewTemplate)

log = logging.getLogger(__name__)

WORKER_PAY = ("daily", "hourly", "piece")
LIVE = ("open", "calibration")                     # cycles where the forms are being filled in
DONE = ("released", "acknowledged")                # forms the person may see the rating of
UNFINISHED = ("self", "manager", "approval")       # left out at a release "without them"
PIP_OPEN = ("pending_hr", "active", "outcome_pending")
CHECKIN_DAYS = 14
MIN_TENURE_DAYS = 90
STATUS_LABEL = {"self": "Self review", "manager": "Manager review", "approval": "In approval",
                "ready": "Ready for calibration", "released": "Released", "acknowledged": "Acknowledged",
                "cancelled": "Left out"}
STAGE_WHO_LABEL = {"skip_manager": "Manager's manager", "department_head": "Department head", "hr": "HR",
                   "people": "Named people"}
VERSION_WINDOW = timedelta(minutes=10)
APPROVAL_REMIND_DAYS = 3
OUTCOME_LABEL = {"successful": "Successful", "extended": "Extended", "not_successful": "Not successful"}

STAFF_COMPETENCIES = [
    {"key": "job_knowledge", "name": "Job knowledge", "description": "Knows the work, the tools and the rules of the role"},
    {"key": "quality", "name": "Quality of work", "description": "Accurate, careful work that rarely needs re-doing"},
    {"key": "ownership", "name": "Ownership", "description": "Takes responsibility, follows through, solves problems"},
    {"key": "communication", "name": "Communication", "description": "Clear, timely and respectful with others"},
    {"key": "teamwork", "name": "Teamwork", "description": "Helps colleagues and works well with other teams"},
]
WORKER_COMPETENCIES = [
    {"key": "attendance", "name": "Attendance", "description": "Comes on time, every shift"},
    {"key": "skill", "name": "Skill", "description": "Does the job well and learns new machines"},
    {"key": "safety", "name": "Safety", "description": "Follows the safety rules and wears the PPE"},
    {"key": "quality", "name": "Quality", "description": "Few rejects; checks own work"},
    {"key": "teamwork", "name": "Teamwork", "description": "Helps others on the line"},
]
STAFF_QUESTIONS = [{"key": "achievements", "text": "What went well this period?"},
                   {"key": "improve", "text": "What could have gone better?"},
                   {"key": "support", "text": "What support would help you next period?"}]
WORKER_QUESTIONS = [{"key": "support", "text": "Anything that would help you do better? (optional)"}]


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _iso(d) -> str | None:
    if d is None:
        return None
    return d.isoformat() + ("Z" if isinstance(d, datetime) and d.tzinfo is None else "")


def _day(d: date | None) -> str:
    if not d:
        return ""
    return f"{d:%d %b}" if d.year == date.today().year else f"{d:%d %b %Y}"


def _person(e: Employee | None) -> dict | None:
    if e is None:
        return None
    from app.services.profile_photo import version
    return {"id": e.id, "name": e.name, "employee_code": e.employee_code, "department": e.department,
            "designation": e.designation, "photo": version(e)}


def is_hr(user: Employee) -> bool:
    # Phase 17 C: a payroll officer is HR but not for reviews and PIPs (they see only their own, like anyone)
    from app.core.permissions import hr_area_allowed
    return user.role == "admin" and hr_area_allowed(user, "performance")


def is_worker(e: Employee) -> bool:
    """Shop floor: paid by the day / hour / piece, from an agency, or with a minimum-wage skill grade."""
    return (e.pay_basis or "monthly") in WORKER_PAY or bool(e.agency_id) or bool(e.skill_grade)


def _hr_ids(db: Session, not_id: int | None = None) -> list[int]:
    return [h.id for h in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True)  # noqa: E712
            if h.id != not_id]


def _tell(db: Session, ids, title: str, message: str, link: str, by: int | None = None, category: str = "task") -> None:
    from app.services.notification_service import notify
    for pid in {i for i in ids if i}:
        notify(db, pid, title=title, message=message, category=category, link=link, created_by=by, commit=False)
    db.commit()


def _whatsapp(db: Session, emp: Employee | None, text: str) -> None:
    """The person on WhatsApp too, if they said yes to it (messaging checks the opt-in). Never raises."""
    if emp is None:
        return
    try:
        from app.services import messaging
        messaging.notify_employee(db, emp, "hr_message", name=(emp.name or "").split(" ")[0], message=text)
    except Exception:  # noqa: BLE001
        log.warning("performance: WhatsApp message failed", exc_info=True)


def _audit(db: Session, action: str, by: int | None, details: dict, request=None, resource_id=None) -> None:
    from app.services.audit_service import log_action
    log_action(db, action, by, details, request=request, resource_type="review_form" if resource_id else None,
               resource_id=resource_id)


# ─────────────────────────────────────────────────────────────── templates

def ensure_defaults(db: Session) -> None:
    if db.query(ReviewTemplate.id).first() is not None:
        return
    db.add(ReviewTemplate(name="Staff review", kind="staff", scale=[dict(s) for s in SCALE_5],
                          competencies=[dict(c) for c in STAFF_COMPETENCIES], questions=[dict(q) for q in STAFF_QUESTIONS],
                          goals_weight=60, self_review=True, peer_feedback=True, is_active=True))
    db.add(ReviewTemplate(name="Shop-floor review", kind="worker", scale=[dict(s) for s in SCALE_5],
                          competencies=[dict(c) for c in WORKER_COMPETENCIES], questions=[dict(q) for q in WORKER_QUESTIONS],
                          goals_weight=0, self_review=True, peer_feedback=False, is_active=True))
    db.commit()


def templates(db: Session, all_: bool = False) -> list[ReviewTemplate]:
    ensure_defaults(db)
    q = db.query(ReviewTemplate)
    if not all_:
        q = q.filter(ReviewTemplate.is_active == True)  # noqa: E712
    return q.order_by(ReviewTemplate.kind, ReviewTemplate.id).all()


def scale_max(t: ReviewTemplate) -> int:
    return max(1, len(t.scale or SCALE_5))


def label_of(t: ReviewTemplate | None, rating: int | None) -> str | None:
    if rating is None:
        return None
    for s in (t.scale if t else SCALE_5) or SCALE_5:
        if int(s.get("value", 0)) == int(rating):
            return s.get("label")
    return str(rating)


def _slug(text: str, used: set) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")[:30] or "item"
    key, n = base, 2
    while key in used:
        key, n = f"{base}_{n}", n + 1
    used.add(key)
    return key


def save_template(db: Session, hr: Employee, t: ReviewTemplate | None, d: dict) -> ReviewTemplate:
    name = str(d.get("name") or "").strip()
    if len(name) < 3:
        raise _err("name", "A name, e.g. Annual staff review")
    kind = d.get("kind") or "staff"
    if kind not in ("staff", "worker"):
        raise _err("kind", "Staff or shop floor")
    was = [x["label"] for x in (t.scale or [])] if t is not None else None
    labels = [str(x or "").strip() for x in (d.get("scale_labels") or was or [s["label"] for s in SCALE_5])]
    if not 3 <= len(labels) <= 10 or any(len(x) < 2 for x in labels):
        raise _err("scale_labels", "3 to 10 points, each with a label")
    comps, used = [], set()
    for i, c in enumerate(d.get("competencies") or []):
        cname = str((c or {}).get("name") or "").strip()[:80]
        if len(cname) < 2:
            raise _err(f"competencies.{i}.name", "The competency's name")
        key = (c or {}).get("key") if (c or {}).get("key") and (c or {}).get("key") not in used else None
        if key:
            used.add(key)
        comps.append({"key": key or _slug(cname, used), "name": cname,
                      "description": str((c or {}).get("description") or "").strip()[:300]})
    if not 1 <= len(comps) <= 15:
        raise _err("competencies", "1 to 15 competencies")
    qs, qused = [], set()
    for i, q in enumerate(d.get("questions") or []):
        text = str((q or {}).get("text") or "").strip()[:300]
        if len(text) < 5:
            raise _err(f"questions.{i}.text", "The question")
        key = (q or {}).get("key") if (q or {}).get("key") and (q or {}).get("key") not in qused else None
        if key:
            qused.add(key)
        qs.append({"key": key or _slug(text, qused), "text": text})
    if len(qs) > 10:
        raise _err("questions", "At most 10 questions")
    try:
        gw = int(d.get("goals_weight") if d.get("goals_weight") is not None else
                 t.goals_weight if t is not None and t.goals_weight is not None else (0 if kind == "worker" else 60))
    except (TypeError, ValueError):
        raise _err("goals_weight", "A number from 0 to 100") from None
    if not 0 <= gw <= 100:
        raise _err("goals_weight", "A number from 0 to 100")
    scale = [{"value": i + 1, "label": x[:40]} for i, x in enumerate(labels)]
    def keep(k: str, default: bool) -> bool:                # not sent: the template's own setting stays
        return bool(d[k]) if d.get(k) is not None else (bool(getattr(t, k)) if t is not None else default)
    self_review, peer_feedback = keep("self_review", True), keep("peer_feedback", kind == "staff")
    # §78: stages may change on a template in use: a form takes them when its manager sends it
    stages = _stages(db, d["stages"]) if d.get("stages") is not None else list(t.stages or []) if t is not None else []
    if t is not None and db.query(ReviewForm.id).filter(ReviewForm.template_id == t.id).first() is not None:
        # reviews already sent read this template: their questions and scale stay as they were
        if ((kind, gw, scale, comps, qs, self_review, peer_feedback)
                != (t.kind, t.goals_weight, t.scale, t.competencies, t.questions, t.self_review, t.peer_feedback)):
            raise HTTPException(409, "Reviews were already sent with this template: only its name and on/off can "
                                     "change. Make a new template for different questions or ratings.")
    if t is None:
        t = ReviewTemplate(created_by=hr.id)
        db.add(t)
    t.name, t.kind, t.goals_weight = name[:120], kind, gw
    t.scale = scale
    t.competencies, t.questions = comps, qs
    t.self_review, t.peer_feedback = self_review, peer_feedback
    t.stages = stages or None
    if d.get("is_active") is not None:
        t.is_active = bool(d.get("is_active"))
    db.commit()
    return t


def _stages(db: Session, raw) -> list[dict]:
    """§78: up to 3 approval stages [{key, name, who, people}] (people only for named people)."""
    if not isinstance(raw, list) or len(raw) > MAX_STAGES:
        raise _err("stages", f"At most {MAX_STAGES} approval stages")
    out, used = [], set()
    for i, s in enumerate(raw):
        if not isinstance(s, dict):
            raise _err(f"stages.{i}", "A stage has a name and who approves it")
        name = str(s.get("name") or "").strip()
        if not 2 <= len(name) <= 40:
            raise _err(f"stages.{i}.name", "The stage's name, 2 to 40 characters")
        who = s.get("who") or "hr"
        if who not in STAGE_WHO:
            raise _err(f"stages.{i}.who", "The manager's manager, the department head, HR or named people")
        people: list[int] = []
        if who == "people":
            try:
                people = sorted({_whole(x) for x in s.get("people") or []})
            except (TypeError, ValueError):
                raise _err(f"stages.{i}.people", "Choose people from the list") from None
            ok = {r[0] for r in db.query(Employee.id).execution_options(skip_scope=True).filter(
                Employee.id.in_(people or [-1]), Employee.is_active == True,  # noqa: E712
                Employee.role.in_(("admin", "manager")))}
            if not people:
                raise _err(f"stages.{i}.people", "Name at least one person")
            if set(people) - ok:
                raise _err(f"stages.{i}.people", "Approvers are active managers or HR people")
        key = s.get("key") if isinstance(s.get("key"), str) and s.get("key") not in used else None
        if key:
            used.add(key)
        out.append({"key": key or _slug(name, used), "name": name, "who": who, "people": people})
    return out


def template_view(t: ReviewTemplate) -> dict:
    return {"id": t.id, "name": t.name, "kind": t.kind, "scale": t.scale or SCALE_5, "competencies": t.competencies or [],
            "questions": t.questions or [], "goals_weight": t.goals_weight, "competency_weight": 100 - (t.goals_weight or 0),
            "self_review": t.self_review, "peer_feedback": t.peer_feedback, "is_active": t.is_active,
            "stages": t.stages or []}


# ─────────────────────────────────────────────────────────────── cycles

DATE_KEYS = ("self_due", "peer_due", "manager_due", "calibration_due", "release_due")


def _ids(v) -> list[int]:
    out = []
    for x in v or []:
        try:
            out.append(int(x))
        except (TypeError, ValueError):
            continue
    return sorted(set(out))


def save_cycle(db: Session, hr: Employee, c: ReviewCycle | None, d: dict) -> ReviewCycle:
    ensure_defaults(db)
    if c is not None and c.status not in ("draft", "open", "calibration"):
        raise HTTPException(409, f"This cycle is {c.status}")
    draft = c is None or c.status == "draft"
    name = str(d.get("name") if d.get("name") is not None else (c.name if c else "")).strip()
    if len(name) < 3:
        raise _err("name", "A name, e.g. Annual review 2026")
    if draft:
        ps, pe = d.get("period_start"), d.get("period_end")
        if not ps:
            raise _err("period_start", "When the period reviewed starts")
        if not pe:
            raise _err("period_end", "When the period reviewed ends")
        if pe < ps:
            raise _err("period_end", "The period ends after it starts")
        tpl = db.get(ReviewTemplate, d.get("template_id") or 0)
        if tpl is None or not tpl.is_active:
            raise _err("template_id", "Choose a template")
        wtpl = None
        if d.get("worker_template_id"):
            wtpl = db.get(ReviewTemplate, d["worker_template_id"])
            if wtpl is None or not wtpl.is_active:
                raise _err("worker_template_id", "Choose the shop-floor template, or none")
        wt = d.get("worker_type") or "all"
        if wt not in WORKER_TYPES:
            raise _err("worker_type", "Everyone, shop floor or staff")
        guide = d.get("guideline")
        if guide is not None:
            try:
                guide = [int(x) for x in guide]
            except (TypeError, ValueError):
                raise _err("guideline", "5 percentages that add up to 100") from None
            if len(guide) != 5 or sum(guide) != 100 or any(x < 0 for x in guide):
                raise _err("guideline", "5 percentages that add up to 100")
        tenure = d.get("min_tenure_days")
        if tenure is None:
            tenure = c.min_tenure_days if c is not None and c.min_tenure_days is not None else MIN_TENURE_DAYS
        try:
            tenure = int(tenure)
        except (TypeError, ValueError):
            raise _err("min_tenure_days", "A number of days from 0 to 3650") from None
        if not 0 <= tenure <= 3650:
            raise _err("min_tenure_days", "A number of days from 0 to 3650")
    dates = {k: (d.get(k) if k in d else (getattr(c, k) if c else None)) for k in DATE_KEYS}
    start = d["period_start"] if draft else c.period_start
    today = date.today()
    for k, v in dates.items():
        if not v:
            continue
        if v < start:
            raise _err(k, f"A due date on or after the period start ({_day(start)})")
        if draft and v < today and (c is None or getattr(c, k) != v):
            raise _err(k, "A due date today or later")
    self_on = bool(d.get("self_review", c.self_review if c else True))
    if not dates["manager_due"]:
        raise _err("manager_due", "When the manager reviews are due")
    if self_on and not dates["self_due"]:
        raise _err("self_due", "When the self reviews are due")
    if dates["self_due"] and dates["self_due"] > dates["manager_due"]:
        raise _err("self_due", "Self reviews are due before the manager reviews")
    if dates["peer_due"] and dates["peer_due"] > dates["manager_due"]:
        raise _err("peer_due", "Peer feedback is due before the manager reviews")
    if dates["calibration_due"] and dates["calibration_due"] < dates["manager_due"]:
        raise _err("calibration_due", "Calibration comes after the manager reviews")
    after = dates["calibration_due"] or dates["manager_due"]
    if dates["release_due"] and dates["release_due"] < after:
        raise _err("release_due", "The release comes after calibration")
    if c is None:
        c = ReviewCycle(created_by=hr.id, status="draft")
        db.add(c)
    c.name = name[:120]
    for k, v in dates.items():
        setattr(c, k, v)
    if draft:
        c.period_start, c.period_end = d["period_start"], d["period_end"]
        c.template_id, c.worker_template_id = tpl.id, wtpl.id if wtpl else None
        c.entity_ids, c.location_ids = _ids(d.get("entity_ids")), _ids(d.get("location_ids"))
        c.department_ids = _ids(d.get("department_ids"))
        c.worker_type, c.joined_before = wt, d.get("joined_before")
        c.min_tenure_days = tenure
        c.self_review = self_on
        c.guideline = guide or list(DEFAULT_GUIDELINE)
    db.commit()
    return c


def participants(db: Session, c: ReviewCycle) -> tuple[list[Employee], list[tuple[Employee, str]]]:
    """Who gets a form, and who matches the filters but is left out (and why)."""
    from app.models.exit import OPEN, ExitCase
    from app.services import org_scope
    leaving = {r[0] for r in db.query(ExitCase.employee_id).filter(ExitCase.status.in_(OPEN))}
    tenure = c.min_tenure_days if c.min_tenure_days is not None else MIN_TENURE_DAYS
    tenure_cut = c.period_end - timedelta(days=tenure) if c.period_end else None
    ent_cache: dict = {}
    included, excluded = [], []
    for e in db.query(Employee).filter(Employee.is_active == True).order_by(Employee.name):  # noqa: E712
        if c.location_ids and e.location_id not in c.location_ids:
            continue
        if c.department_ids and e.department_id not in c.department_ids:
            continue
        if c.entity_ids:
            if e.location_id not in ent_cache:
                ent = org_scope.entity_of(db, e)
                ent_cache[e.location_id] = ent.id if ent else None
            if ent_cache[e.location_id] not in c.entity_ids:
                continue
        w = is_worker(e)
        if (c.worker_type == "worker" and not w) or (c.worker_type == "staff" and w):
            continue
        joined = e.join_date.date() if isinstance(e.join_date, datetime) else e.join_date
        if c.joined_before and joined and joined > c.joined_before:
            excluded.append((e, f"Joined after {_day(c.joined_before)}"))
        elif joined and c.period_end and joined > c.period_end:
            excluded.append((e, f"Joins after the period ends ({_day(c.period_end)})"))
        elif joined and tenure_cut and joined > tenure_cut:
            excluded.append((e, f"Joined less than {tenure} days before the period end"))
        elif (e.employment_status or "confirmed") == "probation":
            excluded.append((e, "On probation"))
        elif e.employment_status == "notice" or e.id in leaving:
            excluded.append((e, "Serving notice"))
        else:
            included.append(e)
    return included, excluded


def preview(db: Session, c: ReviewCycle) -> dict:
    inc, exc = participants(db, c)
    workers = sum(1 for e in inc if is_worker(e))
    return {"count": len(inc), "workers": workers, "staff": len(inc) - workers,
            "people": [{**_person(e), "worker": is_worker(e)} for e in inc[:300]],
            "excluded": [{**_person(e), "reason": why} for e, why in exc[:300]], "excluded_count": len(exc)}


def launch(db: Session, hr: Employee, c: ReviewCycle) -> dict:
    if c.status != "draft":
        raise HTTPException(409, f"This cycle is already {c.status}")
    inc, _ = participants(db, c)
    if not inc:
        raise HTTPException(422, "Nobody matches these filters: widen them first")
    tpl, wtpl = c.template, c.worker_template
    managers: dict[int, int] = {}
    made = []
    for e in inc:
        w = is_worker(e)
        t = wtpl if (w and wtpl is not None) else tpl
        self_on = c.self_review and t.self_review
        f = ReviewForm(cycle_id=c.id, employee_id=e.id, template_id=t.id, manager_id=e.reporting_manager_id, worker=w,
                       status="self" if self_on else "manager")
        db.add(f)
        made.append((f, e, self_on))
        if e.reporting_manager_id:
            managers[e.reporting_manager_id] = managers.get(e.reporting_manager_id, 0) + 1
    c.status, c.launched_at = "open", datetime.utcnow()
    db.commit()
    from app.services.notification_service import notify
    for f, e, self_on in made:
        if self_on:
            notify(db, e.id, title=f"Your self review: {c.name}", category="task", link=f"/performance/forms/{f.id}",
                   message=f"Rate yourself and tell your manager how it went. Due {_day(c.self_due)}.", commit=False)
    for mid, n in managers.items():
        notify(db, mid, title=f"Reviews for your team: {c.name}", category="task", link="/performance?tab=team",
               message=f"{n} review{'s' if n != 1 else ''} to write, due {_day(c.manager_due)}.", commit=False)
    db.commit()
    for f, e, self_on in made:
        if self_on:
            _whatsapp(db, e, f"your self review for {c.name} is open in the HR app. Please fill it in by {_day(c.self_due)}.")
    _audit(db, "review_cycle_launched", hr.id, {"cycle_id": c.id, "forms": len(made)})
    return {"forms": len(made)}


def delete_cycle(db: Session, hr: Employee, c: ReviewCycle, request=None) -> None:
    """37 B5: only a draft is deleted (with any forms it has)."""
    if c.status != "draft":
        raise HTTPException(409, f"This cycle is {c.status}: only a draft can be deleted")
    form_ids = [r[0] for r in db.query(ReviewForm.id).filter(ReviewForm.cycle_id == c.id)]
    if form_ids:
        db.query(PeerRequest).filter(PeerRequest.form_id.in_(form_ids)).delete(synchronize_session=False)
        db.query(CalibrationChange).filter(CalibrationChange.form_id.in_(form_ids)).delete(synchronize_session=False)
        db.query(ReviewFormVersion).filter(ReviewFormVersion.form_id.in_(form_ids)).delete(synchronize_session=False)
        db.query(Pip).filter(Pip.form_id.in_(form_ids)).update({Pip.form_id: None}, synchronize_session=False)
        db.query(ReviewForm).filter(ReviewForm.id.in_(form_ids)).delete(synchronize_session=False)
    cid, details = c.id, {"cycle_id": c.id, "name": c.name, "forms": len(form_ids)}
    db.delete(c)
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "review_cycle_deleted", hr.id, details, request=request, resource_type="review_cycle", resource_id=cid)


def _effective(f: ReviewForm) -> int | None:
    return f.calibrated_rating if f.calibrated_rating is not None else f.proposed_rating


def cycle_view(db: Session, c: ReviewCycle, with_forms: bool = False) -> dict:
    forms = db.query(ReviewForm).filter(ReviewForm.cycle_id == c.id).all()
    counts = {s: 0 for s in STATUS_LABEL}
    for f in forms:
        counts[f.status] = counts.get(f.status, 0) + 1
    out = {"id": c.id, "name": c.name, "status": c.status, "period_start": _iso(c.period_start),
           "period_end": _iso(c.period_end), "template": template_view(c.template) if c.template else None,
           "worker_template": template_view(c.worker_template) if c.worker_template else None,
           "entity_ids": c.entity_ids or [], "location_ids": c.location_ids or [], "department_ids": c.department_ids or [],
           "worker_type": c.worker_type, "joined_before": _iso(c.joined_before),
           "min_tenure_days": c.min_tenure_days if c.min_tenure_days is not None else MIN_TENURE_DAYS,
           "self_review": c.self_review,
           **{k: _iso(getattr(c, k)) for k in DATE_KEYS}, "guideline": c.guideline or list(DEFAULT_GUIDELINE),
           "launched_at": _iso(c.launched_at), "released_at": _iso(c.released_at), "total": len(forms), "counts": counts}
    if with_forms:
        depts: dict[str, dict] = {}
        for f in forms:
            e = f.employee
            d = depts.setdefault((e.department if e else None) or "No department",
                                 {"department": (e.department if e else None) or "No department", "total": 0, "self_done": 0,
                                  "manager_done": 0, "released": 0, "acknowledged": 0})
            d["total"] += 1
            d["self_done"] += 1 if f.self_submitted_at else 0
            d["manager_done"] += 1 if f.manager_submitted_at else 0
            d["released"] += 1 if f.status in DONE else 0
            d["acknowledged"] += 1 if f.status == "acknowledged" else 0
        out["by_department"] = sorted(depts.values(), key=lambda x: x["department"])
        mgrs = {m.id: m for m in db.query(Employee).filter(Employee.id.in_({f.manager_id for f in forms} - {None}))}
        out["forms"] = [{**form_row(f), "manager": _person(mgrs.get(f.manager_id))}
                        for f in sorted(forms, key=lambda x: ((x.employee.name if x.employee else "") or "").lower())]
    return out


def form_row(f: ReviewForm, role: str = "hr") -> dict:
    """A line in a list. The person sees their rating only after the release."""
    show = role != "self" or f.status in DONE
    c = f.cycle
    stage = current_stage(f) if role != "self" else None
    return {"id": f.id, "status": f.status, "status_label": STATUS_LABEL.get(f.status, f.status), "worker": f.worker,
            "approval_stage": stage.get("name") if stage else None,
            "employee": _person(f.employee),
            "cycle": {"id": c.id, "name": c.name, "status": c.status, "period_end": _iso(c.period_end),
                      "self_due": _iso(c.self_due), "manager_due": _iso(c.manager_due)} if c else None,
            "self_done": bool(f.self_submitted_at), "manager_done": bool(f.manager_submitted_at),
            "overall_score": f.overall_score if show and role != "self" else None,
            "proposed_rating": f.proposed_rating if role != "self" else None,
            "calibrated_rating": f.calibrated_rating if role != "self" else None,
            "potential": f.potential if role != "self" else None,
            "final_rating": f.final_rating if show else None,
            "final_label": label_of(f.template, f.final_rating) if show else None}


# ─────────────────────────────────────────────────────────────── who sees what

def _team(db: Session, user: Employee) -> set[int]:
    from app.core.dependencies import team_member_ids
    return set(team_member_ids(user, db, stand_in=False))      # a stand-in approves, nothing more


def manages(db: Session, user: Employee, f: ReviewForm) -> bool:
    if user.id == f.employee_id:
        return False
    return f.manager_id == user.id or f.employee_id in _team(db, user)


def _skip_level(db: Session, user: Employee, emp_id: int, manager_id: int | None) -> bool:
    mid = manager_id
    if mid is None:
        e = db.get(Employee, emp_id)
        mid = e.reporting_manager_id if e else None
    if not mid or mid == user.id:
        return False
    m = db.get(Employee, mid)
    return m is not None and m.reporting_manager_id == user.id


def headed_departments(db: Session, user: Employee) -> set[int]:
    from app.models.department import Department
    return {d.id for d in db.query(Department).filter(Department.head_id == user.id)}


def role_of(db: Session, user: Employee, f: ReviewForm) -> str | None:
    if user.id == f.employee_id:
        return "self"
    if is_hr(user):
        return "hr"
    if manages(db, user, f):
        return "manager"
    if _skip_level(db, user, f.employee_id, f.manager_id):
        return "skip"
    e = f.employee
    if e is not None and e.department_id and e.department_id in headed_departments(db, user):
        return "head"
    if is_approver(db, user, f) or any(h.get("by") == user.id for h in f.approval_history or []
                                       if h.get("action") in ("approved", "returned")):
        return "approver"                         # §78: a stage's approver (now or before)
    if db.query(PeerRequest.id).filter(PeerRequest.form_id == f.id, PeerRequest.peer_id == user.id,
                                       PeerRequest.status.in_(("approved", "answered"))).first():
        return "peer"
    return None


def get_form(db: Session, user: Employee, fid: int) -> tuple[ReviewForm, str]:
    f = db.get(ReviewForm, fid)
    role = role_of(db, user, f) if f is not None else None
    if f is None or role is None or f.cycle is None or f.cycle.status == "draft":
        raise HTTPException(404, "Review not found")
    return f, role


def can_write_manager(db: Session, user: Employee, f: ReviewForm) -> bool:
    return manages(db, user, f) or (is_hr(user) and not f.manager_id and user.id != f.employee_id)


def can_calibrate(db: Session, user: Employee, f: ReviewForm) -> bool:
    if user.id == f.employee_id:
        return False
    if is_hr(user):
        return True
    e = f.employee
    return bool(e and e.department_id and e.department_id in headed_departments(db, user))


# ─────────────────────────────────────────────────────────────── §78: approval stages

def _round(f: ReviewForm) -> int:
    return sum(1 for h in f.approval_history or [] if h.get("action") == "submitted")


def current_stages(f: ReviewForm) -> list[dict]:
    """The stages of the latest round (copied from the template when the manager sent the review)."""
    for h in reversed(f.approval_history or []):
        if h.get("action") == "submitted":
            return h.get("stages") or []
    return []


def current_stage(f: ReviewForm) -> dict | None:
    stages, n = current_stages(f), f.approval_step or 0
    return stages[n - 1] if f.status == "approval" and 1 <= n <= len(stages) else None


class _People:
    """The managers' managers, the department heads and who is active, loaded once for many forms (any scope)."""

    def __init__(self, db: Session, forms):
        from app.models.department import Department
        q = lambda *cols: db.query(*cols).execution_options(skip_scope=True)  # noqa: E731
        mids = {f.manager_id or (f.employee.reporting_manager_id if f.employee is not None else None) for f in forms}
        self.boss = dict(q(Employee.id, Employee.reporting_manager_id).filter(Employee.id.in_(mids - {None} or {-1})))
        depts = {f.employee.department_id for f in forms if f.employee is not None} - {None}
        self.head = dict(q(Department.id, Department.head_id).filter(Department.id.in_(depts or {-1})))
        named = {p for f in forms for s in current_stages(f) for p in (s.get("people") or [])}
        ids = (set(self.boss.values()) | set(self.head.values()) | named) - {None}
        self.active = {r[0] for r in q(Employee.id).filter(Employee.id.in_(ids or {-1}),
                                                           Employee.is_active == True)}  # noqa: E712


def _own(f: ReviewForm, stage: dict, pp: _People) -> set[int]:
    """The stage's own approvers (an HR stage has none), not the person nor the manager who wrote the review."""
    who, e = stage.get("who"), f.employee
    ids: set = set()
    if who == "people":
        ids = set(stage.get("people") or [])
    elif who == "skip_manager":
        ids = {pp.boss.get(f.manager_id or (e.reporting_manager_id if e is not None else None))}
    elif who == "department_head" and e is not None:
        ids = {pp.head.get(e.department_id)}
    return (ids & pp.active) - {f.employee_id, f.manager_by}


def _hr_decides(user: Employee) -> bool:
    """HR with the performance area who may change things (not a read-only auditor)."""
    from app.core.permissions import hr_role_of
    return is_hr(user) and hr_role_of(user) != "auditor"


def stage_approvers(db: Session, f: ReviewForm, stage: dict | None = None, pp: _People | None = None) -> set[int]:
    """Who decides the stage: its own approvers, else HR covering the person (the writer only if nobody else)."""
    stage = stage or current_stage(f)
    if stage is None:
        return set()
    own = _own(f, stage, pp or _People(db, [f])) if stage.get("who") != "hr" else set()
    if own:
        return own
    from app.services import org_scope
    ids = set(org_scope.hr_covering(db, f.employee, "performance")) - {f.employee_id}
    hr = {h.id for h in db.query(Employee).execution_options(skip_scope=True).filter(Employee.id.in_(ids or {-1}))
          if _hr_decides(h)}
    return (hr - {f.manager_by}) or hr


def is_approver(db: Session, user: Employee, f: ReviewForm, pp: _People | None = None) -> bool:
    stage = current_stage(f)
    if stage is None or user.id == f.employee_id:
        return False
    hr = _hr_decides(user)
    if stage.get("who") == "people" and user.id not in (stage.get("people") or []) and not hr:
        return False                                # cheap: most people are no stage's approver
    if stage.get("who") != "hr":
        own = _own(f, stage, pp or _People(db, [f]))
        if own:
            return user.id in own
    if not hr:                                      # an HR stage, or nobody found: HR (the session's scope applies)
        return False
    return user.id != f.manager_by or user.id in stage_approvers(db, f, stage, pp)


def decider_as(db: Session, user: Employee, f: ReviewForm) -> str | None:
    """'approver' (the stage is theirs), 'hr' (HR stepping in on it) or None."""
    if f.status != "approval" or f.cycle is None or f.cycle.status not in LIVE or user.id == f.employee_id:
        return None
    if is_approver(db, user, f):
        return "approver"
    if _hr_decides(user) and user.id != f.manager_by:
        return "hr"
    return None


def _start_approval(f: ReviewForm, user: Employee, stages: list[dict]) -> None:
    entry = {"round": _round(f) + 1, "action": "submitted", "by": user.id, "by_name": user.name,
             "at": _iso(datetime.utcnow()), "stages": [dict(s) for s in stages]}
    f.approval_history = [*(f.approval_history or []), entry]
    f.approval_step, f.status = 1, "approval"


def _tell_stage(db: Session, f: ReviewForm, by: int | None) -> None:
    stage = current_stage(f)
    if stage is not None:
        _tell(db, stage_approvers(db, f, stage), f"Review to approve: {f.employee.name}",
              f"{f.cycle.name} · {stage['name']}", f"/performance/forms/{f.id}", by, category="approval")


def decide_stage(db: Session, user: Employee, f: ReviewForm, approve: bool, note: str | None, request=None) -> ReviewForm:
    if f.status != "approval":
        raise HTTPException(409, "This review is not waiting for an approval")
    if f.cycle.status not in LIVE:
        raise HTTPException(409, f"This cycle is {f.cycle.status}")
    as_ = decider_as(db, user, f)
    if as_ is None:
        raise HTTPException(403, "Someone else approves this stage")
    note = (note or "").strip()
    if not approve and len(note) < 3:
        raise _err("note", "Tell the manager what to change: they read this")
    stages, step = current_stages(f), f.approval_step
    stage, link, writer = stages[step - 1], f"/performance/forms/{f.id}", f.manager_by
    f.approval_history = [*(f.approval_history or []), {
        "round": _round(f), "step": step, "stage": stage.get("name"), "action": "approved" if approve else "returned",
        "by": user.id, "by_name": user.name, "as": as_, "note": note[:500] or None, "at": _iso(datetime.utcnow())}]
    if not approve:
        _version(db, f, "manager", user, "returned", {**_manager_data(f), "note": note[:500], "stage": stage.get("name")})
        f.status, f.approval_step, f.manager_submitted_at, f.manager_by = "manager", None, None, None
    elif step < len(stages):
        f.approval_step = step + 1
    else:
        f.status, f.approval_step = "ready", None
    db.commit()
    _audit(db, "performance_stage_approved" if approve else "performance_stage_returned", user.id,
           {"form_id": f.id, "employee_id": f.employee_id, "stage": stage.get("name"), "step": step,
            "stepped_in": as_ == "hr", "note": note[:500] or None}, request=request, resource_id=f.id)
    if not approve:
        _tell(db, [writer or f.manager_id], f"Review sent back: {f.employee.name}", f"{stage.get('name')}: {note[:300]}",
              link, user.id)
    elif f.status == "approval":
        _tell_stage(db, f, user.id)
    else:
        _tell(db, [writer or f.manager_id], f"Review approved: {f.employee.name}",
              f"{f.cycle.name}: every stage approved, ready for calibration.", link, user.id)
    return f


def _since(f: ReviewForm) -> datetime | None:
    """When the current stage started (the send, or the approval before it)."""
    for h in reversed(f.approval_history or []):
        if h.get("action") in ("submitted", "approved") and h.get("at"):
            try:
                return datetime.fromisoformat(str(h["at"]).rstrip("Z"))
            except ValueError:
                return None
    return None


def approval_view(db: Session, f: ReviewForm) -> dict | None:
    hist = f.approval_history or []
    stages = current_stages(f) or (f.template.stages if f.template is not None else None) or []
    if not stages and not hist:
        return None
    cur = current_stage(f)
    people = sorted(stage_approvers(db, f, cur)) if cur else []
    names = {e.id: e.name for e in db.query(Employee).execution_options(skip_scope=True)
             .filter(Employee.id.in_(people[:20] or [-1]))}
    return {"step": f.approval_step if cur else None, "round": _round(f), "since": _iso(_since(f)) if cur else None,
            "stages": [{"name": s.get("name"), "who": s.get("who"), "who_label": STAGE_WHO_LABEL.get(s.get("who"))}
                       for s in stages],
            "current": {"name": cur.get("name"), "who_label": STAGE_WHO_LABEL.get(cur.get("who")),
                        "people": [{"id": i, "name": names[i]} for i in people if i in names]} if cur else None,
            "history": [{k: h.get(k) for k in ("round", "action", "step", "stage", "by_name", "as", "note", "at")}
                        for h in hist]}


# ─────────────────────────────────────────────────────────────── the data panel and the score

def goals_in_period(db: Session, emp_id: int, start: date, end: date) -> list:
    from app.models.goal import Goal
    return (db.query(Goal).filter(Goal.employee_id == emp_id, Goal.status != "cancelled", Goal.due_date.isnot(None),
                                  Goal.due_date >= start, Goal.due_date <= end).order_by(Goal.due_date).all())


def goals_pct(goals: list) -> float | None:
    """The weighted average progress (0-100) of the goals; None without goals."""
    total = sum(max(g.weight or 0, 0) for g in goals)
    if not goals or total <= 0:
        return None
    return round(sum(g.progress_percentage * max(g.weight or 0, 0) for g in goals) / total, 1)


def score(t: ReviewTemplate, ratings: dict, gpct: float | None) -> dict:
    """The competencies' average and the goals (their progress put on the scale: 0% = 1, 100% = top),
    weighted by the template (goals % / competencies %); without goals the competencies count 100%."""
    n = scale_max(t)
    keys = [c["key"] for c in t.competencies or []]
    vals = [int(ratings[k]) for k in keys if ratings.get(k) is not None]
    comp = round(sum(vals) / len(vals), 2) if vals else None
    gscore = round(1 + (n - 1) * gpct / 100, 2) if gpct is not None else None
    gw = (t.goals_weight or 0) if gscore is not None else 0
    cw = (100 - (t.goals_weight or 0)) if comp is not None else 0
    if gw + cw == 0:
        overall = comp if comp is not None else gscore
    else:
        overall = round(((gscore or 0) * gw + (comp or 0) * cw) / (gw + cw), 2)
    suggested = None if overall is None else max(1, min(n, int(overall + 0.5)))
    return {"goals_pct": gpct, "goals_score": gscore, "competency_score": comp, "overall": overall, "suggested": suggested,
            "goals_weight": gw, "competency_weight": cw}


def data_panel(db: Session, f: ReviewForm) -> dict:
    """The facts of the period: attendance, overtime, goals, production (shop floor), safety, skills."""
    from sqlalchemy import func

    from app.models.attendance import AttendanceLog
    from app.models.shopfloor import SKILL_LEVELS, EmployeeSkill, PieceRate, ProductionEntry, SafetyIncident, Skill
    c, emp = f.cycle, f.employee
    start, end = c.period_start, c.period_end
    out: dict = {"from": _iso(start), "to": _iso(end)}
    try:
        from app.services.probation import attendance_summary
        out["attendance"] = attendance_summary(db, emp, start, end)
    except Exception:  # noqa: BLE001  (a panel that can't be worked out never blocks the review)
        log.warning("performance: attendance summary failed", exc_info=True)
        out["attendance"] = None
    ot = (db.query(func.coalesce(func.sum(AttendanceLog.overtime_minutes), 0))
          .filter(AttendanceLog.employee_id == emp.id, AttendanceLog.date >= start, AttendanceLog.date <= end).scalar())
    out["overtime_hours"] = round((ot or 0) / 60, 1)
    goals = goals_in_period(db, emp.id, start, end)
    out["goals"] = [{"id": g.id, "title": g.title, "category": g.category, "weight": g.weight,
                     "progress": g.progress_percentage, "status": g.status, "due_date": _iso(g.due_date)} for g in goals]
    out["goals_pct"] = goals_pct(goals)
    rows = (db.query(ProductionEntry, PieceRate).join(PieceRate, PieceRate.id == ProductionEntry.piece_rate_id)
            .filter(ProductionEntry.employee_id == emp.id, ProductionEntry.date >= start, ProductionEntry.date <= end).all())
    if rows:
        good = sum(e.quantity or 0 for e, _ in rows)
        bad = sum(e.rejected or 0 for e, _ in rows)
        target = sum(t for t in {(e.date, r.id): (r.target_per_day or 0) for e, r in rows}.values())
        out["production"] = {"days": len({e.date for e, _ in rows}), "good": good, "rejected": bad,
                             "reject_pct": round(bad / (good + bad) * 100, 1) if good + bad else None,
                             "target": target or None, "target_pct": round(good / target * 100, 1) if target else None}
    else:
        out["production"] = None
    incidents = [i for i in db.query(SafetyIncident).filter(SafetyIncident.occurred_at >= datetime.combine(start, datetime.min.time()),
                                                            SafetyIncident.occurred_at < datetime.combine(end + timedelta(days=1), datetime.min.time()))
                 if emp.id in (i.people or [])]
    out["safety"] = {"incidents": len(incidents), "days_lost": sum(i.days_lost or 0 for i in incidents),
                     "kinds": sorted({i.kind for i in incidents})}
    out["skills"] = [{"name": s.name, "level": es.level, "level_label": SKILL_LEVELS.get(es.level, str(es.level))}
                     for es, s in db.query(EmployeeSkill, Skill).join(Skill, Skill.id == EmployeeSkill.skill_id)
                     .filter(EmployeeSkill.employee_id == emp.id).order_by(Skill.name)]
    try:                                                     # Phase 15 C: praise and suggestions in the period
        from app.services import okr
        out["feedback"] = okr.feedback_summary(db, emp.id, start, end)
    except Exception:  # noqa: BLE001
        out["feedback"] = None
    return out


# ─────────────────────────────────────────────────────────────── peers

def peer_summary(f: ReviewForm, peers: list[PeerRequest], named: bool) -> dict:
    answered = [p for p in peers if p.status == "answered"]
    if named:
        return {"answered": len(answered), "shown": True,
                "items": [{"id": p.id, "peer": _person(p.peer), "status": p.status, "ratings": p.ratings or {},
                           "comment": p.comment, "answered_at": _iso(p.answered_at)} for p in peers]}
    if len(answered) < MIN_PEERS_SHOWN:                     # too few to be anonymous: nothing at all
        return {"answered": len(answered), "shown": False, "needed": MIN_PEERS_SHOWN}
    keys = [c["key"] for c in (f.template.competencies or [])]
    avg = {}
    for k in keys:
        vals = [int((p.ratings or {})[k]) for p in answered if (p.ratings or {}).get(k) is not None]
        if vals:
            avg[k] = round(sum(vals) / len(vals), 1)
    return {"answered": len(answered), "shown": True, "averages": avg,
            "comments": sorted(p.comment.strip() for p in answered if (p.comment or "").strip())}


def nominate(db: Session, user: Employee, f: ReviewForm, peer_ids: list[int]) -> list[PeerRequest]:
    if user.id != f.employee_id:
        raise HTTPException(403, "Only the person reviewed chooses their peers")
    if not f.template.peer_feedback:
        raise HTTPException(409, "This review has no peer feedback")
    if f.cycle.status != "open" or f.status not in ("self", "manager"):
        raise HTTPException(409, "Peers can't be added any more")
    existing = db.query(PeerRequest).filter(PeerRequest.form_id == f.id).all()
    live = [p for p in existing if p.status not in ("rejected", "declined")]
    if not isinstance(peer_ids, list) or any(isinstance(x, bool) or not str(x).strip().isdigit() for x in peer_ids):
        raise _err("peer_ids", "Choose colleagues from the list")
    ids = [i for i in dict.fromkeys(int(str(x).strip()) for x in peer_ids) if i not in {p.peer_id for p in existing}]
    if not ids:
        raise _err("peer_ids", "Choose at least one colleague")
    if len(live) + len(ids) > MAX_PEERS:
        raise _err("peer_ids", f"At most {MAX_PEERS} peers")
    out = []
    for pid in ids:
        if pid in (f.employee_id, f.manager_id):
            raise _err("peer_ids", "A peer is a colleague: not yourself or your manager")
        p = db.get(Employee, pid)
        if p is None or not p.is_active:
            raise _err("peer_ids", "Choose people who work here now")
        r = PeerRequest(form_id=f.id, employee_id=f.employee_id, peer_id=pid, status="nominated")
        db.add(r)
        out.append(r)
    db.commit()
    approver = [f.manager_id] if f.manager_id else _hr_ids(db, f.employee_id)
    _tell(db, approver, "Peers to approve", f"{f.employee.name} chose {len(out)} peer{'s' if len(out) != 1 else ''} "
          f"for {f.cycle.name}.", f"/performance/forms/{f.id}", user.id, category="approval")
    return out


def _peer(db: Session, rid: int) -> PeerRequest:
    r = db.get(PeerRequest, rid)
    if r is None or r.form is None:
        raise HTTPException(404, "Peer request not found")
    return r


def decide_peer(db: Session, user: Employee, r: PeerRequest, approve: bool) -> PeerRequest:
    f = r.form
    if not can_write_manager(db, user, f):
        raise HTTPException(403, "The manager approves the peers")
    if r.status != "nominated":
        raise HTTPException(409, f"This peer is already {r.status}")
    r.status, r.decided_by = ("approved" if approve else "rejected"), user.id
    db.commit()
    if approve:
        _tell(db, [r.peer_id], f"Feedback for {f.employee.name}",
              f"{f.employee.name} asked for your feedback ({f.cycle.name}). It takes 2 minutes; they won't see your name.",
              f"/performance/forms/{f.id}", user.id)
    return r


def answer_peer(db: Session, user: Employee, r: PeerRequest, ratings: dict, comment: str | None) -> PeerRequest:
    f = r.form
    if r.peer_id != user.id:
        raise HTTPException(403, "Only the peer asked answers")
    if r.status != "approved":
        raise HTTPException(409, "This request is not waiting for your answer")
    if f.cycle.status not in LIVE:
        raise HTTPException(409, "This review cycle has moved on")
    r.ratings = _ratings(f.template, ratings, "ratings")
    r.comment = (comment or "").strip()[:2000] or None
    r.status, r.answered_at = "answered", datetime.utcnow()
    db.commit()
    return r


def decline_peer(db: Session, user: Employee, r: PeerRequest) -> PeerRequest:
    if r.peer_id != user.id:
        raise HTTPException(403, "Only the peer asked can decline")
    if r.status != "approved":
        raise HTTPException(409, "This request is not waiting for your answer")
    r.status = "declined"
    db.commit()
    return r


# ─────────────────────────────────────────────────────────────── self and manager reviews

def _whole(v) -> int:
    """A whole number (4, 4.0, "4"); 4.7 or "abc" raise ValueError, never rounded down quietly."""
    if isinstance(v, bool):
        raise ValueError(v)
    if isinstance(v, float):
        if not v.is_integer():
            raise ValueError(v)
        return int(v)
    return int(str(v).strip())


def _ratings(t: ReviewTemplate, ratings: dict | None, field: str, required: bool = True) -> dict:
    n, out = scale_max(t), {}
    ratings = ratings or {}
    for c in t.competencies or []:
        v = ratings.get(c["key"])
        if v in (None, ""):
            if required:
                raise _err(f"{field}.{c['key']}", f"Rate {c['name'].lower()}")
            continue
        try:
            v = _whole(v)
        except (TypeError, ValueError):
            raise _err(f"{field}.{c['key']}", f"A whole number, 1 to {n}") from None
        if not 1 <= v <= n:
            raise _err(f"{field}.{c['key']}", f"1 to {n}")
        out[c["key"]] = v
    return out


def _answers(t: ReviewTemplate, answers: dict | None) -> dict:
    answers = answers or {}
    return {q["key"]: str(answers.get(q["key"]) or "").strip()[:3000] for q in t.questions or []
            if str(answers.get(q["key"]) or "").strip()}


def save_self(db: Session, user: Employee, f: ReviewForm, d: dict, submit: bool, request=None) -> ReviewForm:
    if user.id != f.employee_id:
        raise HTTPException(403, "Only the person fills in their self review")
    if f.status != "self" or f.cycle.status != "open":
        raise HTTPException(409, "Your self review is already sent" if f.self_submitted_at else "The self review is closed")
    t = f.template
    n = scale_max(t)
    goal_ids = {g.id for g in goals_in_period(db, f.employee_id, f.cycle.period_start, f.cycle.period_end)}
    goal_ratings = {}
    for k, v in (d.get("goal_ratings") or {}).items():
        try:
            gid = int(k)
        except (TypeError, ValueError):
            continue
        if gid not in goal_ids or v in (None, ""):
            continue
        try:
            v = _whole(v)
        except (TypeError, ValueError):
            raise _err(f"goal_ratings.{gid}", f"A whole number, 1 to {n}") from None
        if not 1 <= v <= n:
            raise _err(f"goal_ratings.{gid}", f"1 to {n}")
        goal_ratings[str(gid)] = v
    f.self_answers = {"ratings": _ratings(t, d.get("ratings"), "ratings", required=submit),
                      "goal_ratings": goal_ratings, "answers": _answers(t, d.get("answers"))}
    if submit:
        f.self_submitted_at, f.status = datetime.utcnow(), "manager"
    _version(db, f, "self", user, "submitted" if submit else "draft", _self_data(f))
    db.commit()
    if submit:
        _audit(db, "performance_self_review", user.id, {"form_id": f.id, "employee_id": f.employee_id,
                                                        "cycle_id": f.cycle_id}, request=request, resource_id=f.id)
        _tell(db, [f.manager_id] if f.manager_id else _hr_ids(db, f.employee_id), f"Self review in: {f.employee.name}",
              f"{f.cycle.name}: your review is next (due {_day(f.cycle.manager_due)}).", f"/performance/forms/{f.id}", user.id)
    return f


def save_manager(db: Session, user: Employee, f: ReviewForm, d: dict, submit: bool, request=None) -> ReviewForm:
    if not can_write_manager(db, user, f):
        raise HTTPException(403, "The manager writes this review")
    if f.status not in ("self", "manager") or f.cycle.status not in LIVE:
        raise HTTPException(409, "This review is already sent" if f.manager_submitted_at else "This review is closed")
    t = f.template
    n = scale_max(t)
    ratings = _ratings(t, d.get("ratings"), "ratings", required=submit)
    comment = (d.get("comment") or "").strip()
    proposed, potential = d.get("proposed_rating"), d.get("potential") or None
    if submit:
        if f.status == "self" and f.cycle.self_due and date.today() <= f.cycle.self_due:
            raise HTTPException(409, f"Wait for their self review (due {_day(f.cycle.self_due)})")
        if len(comment) < 10:
            raise _err("comment", "A few sentences on how the period went: they read this")
        if proposed in (None, ""):
            raise _err("proposed_rating", "Propose a rating")
        if potential is None:
            raise _err("potential", "Their potential: low, medium or high")
    if proposed not in (None, ""):
        try:
            proposed = int(proposed)
        except (TypeError, ValueError):
            raise _err("proposed_rating", f"1 to {n}") from None
        if not 1 <= proposed <= n:
            raise _err("proposed_rating", f"1 to {n}")
    else:
        proposed = None
    if potential is not None and potential not in POTENTIALS:
        raise _err("potential", "Low, medium or high")
    gpct = goals_pct(goals_in_period(db, f.employee_id, f.cycle.period_start, f.cycle.period_end))
    s = score(t, ratings, gpct)
    f.manager_answers = {"ratings": ratings, "answers": _answers(t, d.get("answers"))}
    f.manager_comment = comment[:5000] or None
    f.proposed_rating, f.potential = proposed, potential
    f.goals_pct, f.goals_score, f.competency_score, f.overall_score = s["goals_pct"], s["goals_score"], s["competency_score"], s["overall"]
    stages = [dict(x) for x in (t.stages or [])]
    if submit:
        f.manager_submitted_at, f.manager_by = datetime.utcnow(), user.id
        if stages:                                          # §78: the approval stages first
            _start_approval(f, user, stages)
        else:
            f.status = "ready"
    _version(db, f, "manager", user, "submitted" if submit else "draft", _manager_data(f))
    db.commit()
    if submit:
        _audit(db, "performance_manager_review", user.id, {"form_id": f.id, "employee_id": f.employee_id,
                                                           "proposed_rating": proposed, "overall": s["overall"],
                                                           "stages": len(stages)},
               request=request, resource_id=f.id)
        _tell_stage(db, f, user.id)
    return f


# ─────────────────────────────────────────────────────────────── §78: versions

def _self_data(f: ReviewForm) -> dict:
    a = f.self_answers or {}
    return {"ratings": dict(a.get("ratings") or {}), "goal_ratings": dict(a.get("goal_ratings") or {}),
            "answers": dict(a.get("answers") or {})}


def _manager_data(f: ReviewForm) -> dict:
    a = f.manager_answers or {}
    return {"ratings": dict(a.get("ratings") or {}), "answers": dict(a.get("answers") or {}),
            "comment": f.manager_comment, "proposed_rating": f.proposed_rating, "potential": f.potential,
            "overall": f.overall_score}


def _version(db: Session, f: ReviewForm, part: str, user: Employee, action: str, data: dict) -> ReviewFormVersion:
    """A new version, or (a draft by the same person within 10 minutes of their last draft) that draft again."""
    last = (db.query(ReviewFormVersion).filter(ReviewFormVersion.form_id == f.id, ReviewFormVersion.part == part)
            .order_by(ReviewFormVersion.number.desc()).first())
    now = datetime.utcnow()
    if (action == "draft" and last is not None and last.action == "draft" and last.by_id == user.id
            and last.at is not None and now - last.at <= VERSION_WINDOW):
        last.data, last.at = data, now
        return last
    v = ReviewFormVersion(form_id=f.id, part=part, number=(last.number if last is not None else 0) + 1, data=data,
                          action=action, by_id=user.id, at=now)
    db.add(v)
    return v


def version_parts(db: Session, user: Employee, f: ReviewForm) -> list[str]:
    """HR sees both parts' history; each author their own part."""
    if user.id == f.employee_id:
        return ["self"]
    if is_hr(user):
        return list(VERSION_PARTS)
    if can_write_manager(db, user, f) or db.query(ReviewFormVersion.id).filter(
            ReviewFormVersion.form_id == f.id, ReviewFormVersion.part == "manager",
            ReviewFormVersion.by_id == user.id, ReviewFormVersion.action != "returned").first():
        return ["manager"]
    return []


def _part_of(db: Session, user: Employee, f: ReviewForm, part: str) -> str:
    if part not in VERSION_PARTS:
        raise _err("part", "Self or manager")
    if part not in version_parts(db, user, f):
        raise HTTPException(403, "Only HR and the author see this part's history")
    return part


def _version_row(v: ReviewFormVersion, names: dict) -> dict:
    return {"id": v.id, "part": v.part, "number": v.number, "action": v.action, "at": _iso(v.at),
            "by": {"id": v.by_id, "name": names.get(v.by_id)} if v.by_id else None, "data": v.data or {}}


def versions(db: Session, user: Employee, f: ReviewForm) -> dict:
    parts = version_parts(db, user, f)
    rows = (db.query(ReviewFormVersion).filter(ReviewFormVersion.form_id == f.id,
                                               ReviewFormVersion.part.in_(parts or ["-"]))
            .order_by(ReviewFormVersion.part, ReviewFormVersion.number.desc()).all())
    names = {e.id: e.name for e in db.query(Employee).execution_options(skip_scope=True)
             .filter(Employee.id.in_({v.by_id for v in rows} - {None} or {-1}))}
    return {"parts": {p: [_version_row(v, names) for v in rows if v.part == p] for p in parts}}


def _fields(t: ReviewTemplate, data: dict, goals: dict) -> dict:
    """{key: (label, value)} of a version, in the form's order."""
    out: dict = {}
    r, a = data.get("ratings") or {}, data.get("answers") or {}
    for c in t.competencies or []:
        out[f"ratings.{c['key']}"] = (c["name"], r.get(c["key"]))
    for gid, v in sorted((data.get("goal_ratings") or {}).items(), key=lambda x: str(x[0])):
        out[f"goal_ratings.{gid}"] = (f"Goal: {goals.get(str(gid)) or '#' + str(gid)}", v)
    for q in t.questions or []:
        out[f"answers.{q['key']}"] = (q["text"], a.get(q["key"]))
    for k, label in (("comment", "Comment"), ("proposed_rating", "Proposed rating"), ("potential", "Potential"),
                     ("overall", "Overall score"), ("note", "Sent back with")):
        if k in data:
            out[k] = (label, data.get(k))
    return out


def compare_versions(db: Session, user: Employee, f: ReviewForm, part: str, a: int, b: int) -> dict:
    part = _part_of(db, user, f, part)
    rows = {v.number: v for v in db.query(ReviewFormVersion).filter(
        ReviewFormVersion.form_id == f.id, ReviewFormVersion.part == part, ReviewFormVersion.number.in_((a, b)))}
    if a not in rows or b not in rows:
        raise HTTPException(404, "Version not found")
    from app.models.goal import Goal
    gids = set()
    for v in rows.values():
        for k in ((v.data or {}).get("goal_ratings") or {}):
            try:
                gids.add(int(k))
            except (TypeError, ValueError):
                continue
    goals = {str(g.id): g.title for g in db.query(Goal).filter(Goal.id.in_(gids or {-1}))}
    fa, fb = _fields(f.template, rows[a].data or {}, goals), _fields(f.template, rows[b].data or {}, goals)
    names = {e.id: e.name for e in db.query(Employee).execution_options(skip_scope=True)
             .filter(Employee.id.in_({rows[a].by_id, rows[b].by_id} - {None} or {-1}))}
    fields = []
    for k in [*fa, *[k for k in fb if k not in fa]]:
        label = (fa.get(k) or fb.get(k))[0]
        va, vb = (fa.get(k) or (None, None))[1], (fb.get(k) or (None, None))[1]
        fields.append({"key": k, "label": label, "a": va, "b": vb, "changed": va != vb})
    meta = lambda v: {k: x for k, x in _version_row(v, names).items() if k != "data"}  # noqa: E731
    return {"part": part, "a": meta(rows[a]), "b": meta(rows[b]), "fields": fields,
            "changed": sum(1 for x in fields if x["changed"])}


def ai_draft(db: Session, user: Employee, f: ReviewForm) -> str:
    """A first draft of the manager's comment from the data (the manager edits it before saving)."""
    if not can_write_manager(db, user, f):
        raise HTTPException(403, "The manager writes this review")
    from app.services import ai_model, llm_service
    panel = data_panel(db, f)
    t, e = f.template, f.employee
    names = {c["key"]: c["name"] for c in t.competencies or []}
    lines = [f"Employee: {e.name}", f"Designation: {e.designation or '-'}", f"Department: {e.department or '-'}",
             f"Period: {f.cycle.period_start} to {f.cycle.period_end}", f"Role type: {'shop floor' if f.worker else 'staff'}"]
    a = panel.get("attendance") or {}
    if a:
        lines.append(f"Attendance: present {a.get('present', 0)}, late {a.get('late', 0)}, half days {a.get('half_day', 0)}, "
                     f"absent {a.get('absent', 0)}, on leave {a.get('leave', 0)}, average hours {a.get('avg_hours') or '-'}")
    lines.append(f"Overtime: {panel['overtime_hours']} hours")
    for g in panel["goals"]:
        lines.append(f"Goal: {g['title']} (weight {g['weight']:g}): {g['progress']:g}% done")
    if panel.get("production"):
        p = panel["production"]
        lines.append(f"Production: {p['good']:g} good, {p['rejected']:g} rejected over {p['days']} days"
                     + (f", {p['target_pct']}% of target" if p.get("target_pct") is not None else ""))
    lines.append(f"Safety incidents involving them: {panel['safety']['incidents']}")
    if panel["skills"]:
        lines.append("Skills: " + ", ".join(f"{s['name']} ({s['level_label']})" for s in panel["skills"]))
    own = (f.self_answers or {}).get("ratings") or {}
    if f.self_submitted_at and own:
        lines.append("Self ratings: " + ", ".join(f"{names.get(k, k)} {v}" for k, v in own.items()))
    mine = ((f.manager_answers or {}).get("ratings") or {})
    if mine:
        lines.append("Manager's ratings so far: " + ", ".join(f"{names.get(k, k)} {v}" for k, v in mine.items()))
    system = ("You are an experienced manager writing a fair, specific performance review comment for a factory or office "
              "employee. Base it ONLY on the data given; do not invent projects, skills or events. Plain text only, no "
              "markdown symbols. 120 to 200 words: what went well, what to improve, and one or two concrete next steps. "
              "Balance achievements with areas of improvement. Be honest but respectful.")
    try:
        resp = llm_service.complete(db, messages=[{"role": "system", "content": system},
                                                  {"role": "user", "content": "\n".join(lines)}],
                                    temperature=0.5, max_tokens=700)
        text = (resp.choices[0].message.content or "").strip()
    except ai_model.AIUnavailable as e:
        raise HTTPException(503, str(e)) from None
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001  (the AI's failure, in words)
        raise HTTPException(502, ai_model.describe_error(e)) from None
    if not text:
        raise HTTPException(502, "The AI model returned an empty draft. Please try again.")
    return text.replace("**", "").replace("##", "")


# ─────────────────────────────────────────────────────────────── calibration and release

def calibrate(db: Session, user: Employee, f: ReviewForm, rating: int | None, potential: str | None, reason: str | None,
              request=None) -> ReviewForm:
    if not can_calibrate(db, user, f):
        raise HTTPException(403, "HR and the department head calibrate")
    if f.cycle.status not in LIVE:
        raise HTTPException(409, f"This cycle is {f.cycle.status}")
    if f.status != "ready":
        raise HTTPException(409, "The manager's review isn't in yet")
    n = scale_max(f.template)
    if rating is not None and not 1 <= int(rating) <= n:
        raise _err("rating", f"1 to {n}")
    if potential is not None and potential not in POTENTIALS:
        raise _err("potential", "Low, medium or high")
    before_r, before_p = _effective(f), f.potential
    to_r = int(rating) if rating is not None else before_r
    to_p = potential if potential is not None else before_p
    if to_r == before_r and to_p == before_p:
        raise _err("rating", "Nothing changed")
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise _err("reason", "Say why: it is kept with the change")
    db.add(CalibrationChange(form_id=f.id, employee_id=f.employee_id, from_rating=before_r, to_rating=to_r,
                             from_potential=before_p, to_potential=to_p, reason=reason[:500], changed_by=user.id))
    f.calibrated_rating, f.potential = to_r, to_p
    if f.cycle.status == "open":
        f.cycle.status = "calibration"
    db.commit()
    _audit(db, "performance_calibrated", user.id, {"form_id": f.id, "employee_id": f.employee_id, "from": before_r,
                                                   "to": to_r, "from_potential": before_p, "to_potential": to_p,
                                                   "reason": reason[:500]}, request=request, resource_id=f.id)
    return f


def _band(r: int | None, n: int) -> str | None:
    if r is None:
        return None
    lo = max(1, round(n * 2 / 5))           # 5 points: 1-2 low, 3 middle, 4-5 high
    return "low" if r <= lo else "high" if r >= n - lo + 1 else "medium"


def calibration_view(db: Session, user: Employee, c: ReviewCycle) -> dict:
    forms = [f for f in db.query(ReviewForm).filter(ReviewForm.cycle_id == c.id, ReviewForm.status.in_(("ready", *DONE))).all()]
    if not is_hr(user):
        heads = headed_departments(db, user)
        forms = [f for f in forms if f.employee and f.employee.department_id in heads and f.employee_id != user.id]
    n = scale_max(c.template)
    grid = {f"{p}-{b}": [] for p in POTENTIALS for b in ("low", "medium", "high")}
    dist = {i: 0 for i in range(1, n + 1)}
    depts: dict[str, dict] = {}
    for f in forms:
        r = _effective(f) if f.final_rating is None else f.final_rating
        band = _band(r, n)
        if band and f.potential:
            grid[f"{f.potential}-{band}"].append({"form_id": f.id, "name": f.employee.name, "rating": r})
        if r is not None:
            dist[r] = dist.get(r, 0) + 1
            dn = f.employee.department or "No department"
            dd = depts.setdefault(dn, {i: 0 for i in range(1, n + 1)})
            dd[r] = dd.get(r, 0) + 1
    guide = c.guideline or list(DEFAULT_GUIDELINE)
    warnings = []

    def check(name: str, counts: dict) -> None:
        total = sum(counts.values())
        if total < 5 or len(guide) != n:
            return
        for i in range(1, n + 1):
            pct = round(counts.get(i, 0) / total * 100)
            if abs(pct - guide[i - 1]) > 10:
                warnings.append(f"{name}: {pct}% rated {label_of(c.template, i)} (guideline {guide[i - 1]}%)")
    check("Everyone", dist)
    for dn, counts in sorted(depts.items()):
        check(dn, counts)
    changes = (db.query(CalibrationChange).filter(CalibrationChange.form_id.in_([f.id for f in forms] or [0]))
               .order_by(CalibrationChange.created_at.desc()).limit(200).all())
    names = {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_({x.changed_by for x in changes} - {None}))}
    total = sum(dist.values())
    return {"cycle": {"id": c.id, "name": c.name, "status": c.status}, "scale": c.template.scale or SCALE_5,
            "guideline": guide, "nine_box": grid, "warnings": warnings,
            "distribution": [{"rating": i, "label": label_of(c.template, i), "count": dist.get(i, 0),
                              "pct": round(dist.get(i, 0) / total * 100) if total else 0,
                              "guideline": guide[i - 1] if len(guide) == n else None} for i in range(1, n + 1)],
            "by_department": [{"department": dn, "counts": [counts.get(i, 0) for i in range(1, n + 1)],
                               "total": sum(counts.values())} for dn, counts in sorted(depts.items())],
            "forms": [{**form_row(f), "effective_rating": _effective(f), "band": _band(_effective(f), n),
                       "can_calibrate": can_calibrate(db, user, f) and f.status == "ready" and c.status in LIVE}
                      for f in sorted(forms, key=lambda x: (x.employee.name or "").lower())],
            "changes": [{"id": x.id, "form_id": x.form_id, "from_rating": x.from_rating, "to_rating": x.to_rating,
                         "from_potential": x.from_potential, "to_potential": x.to_potential, "reason": x.reason,
                         "by": names.get(x.changed_by), "at": _iso(x.created_at)} for x in changes]}


def release(db: Session, hr: Employee, c: ReviewCycle, include_incomplete: bool = False, request=None) -> dict:
    if not is_hr(hr):
        raise HTTPException(403, "HR releases the ratings")
    if c.status not in LIVE:
        raise HTTPException(409, f"This cycle is {c.status}")
    forms = db.query(ReviewForm).filter(ReviewForm.cycle_id == c.id).all()
    open_ = [f for f in forms if f.status in UNFINISHED]
    if open_ and not include_incomplete:
        raise HTTPException(409, f"{len(open_)} review{'s are' if len(open_) != 1 else ' is'} not finished. "
                                 "Finish them, or release without them.")
    now = datetime.utcnow()
    released = []
    for f in forms:
        if f.status == "ready":
            f.final_rating = _effective(f)
            f.status, f.released_at = "released", now
            released.append(f)
        elif f.status in UNFINISHED:
            f.status, f.approval_step = "cancelled", None
    c.status, c.released_at, c.released_by = "released", now, hr.id
    db.commit()
    for f in released:
        _tell(db, [f.employee_id], f"Your review is ready: {c.name}",
              "See your rating and your manager's comments, then acknowledge it.", f"/performance/forms/{f.id}", hr.id)
        _whatsapp(db, f.employee, f"your review for {c.name} is ready in the HR app. Please read it and acknowledge it.")
    _audit(db, "review_cycle_released", hr.id, {"cycle_id": c.id, "released": len(released),
                                                "left_out": len(open_) if include_incomplete else 0}, request=request)
    return {"released": len(released), "left_out": len(open_)}


def close(db: Session, hr: Employee, c: ReviewCycle) -> ReviewCycle:
    if c.status != "released":
        raise HTTPException(409, "Release the ratings first")
    c.status, c.closed_at = "closed", datetime.utcnow()
    db.commit()
    return c


def _hr_category(db: Session, user: Employee):
    from app.services import helpdesk
    cats = helpdesk.categories(db, user)
    return (next((x for x in cats if (x.name or "").strip().lower() == "hr" and not x.confidential), None)
            or next((x for x in cats if not x.confidential), None))


def acknowledge(db: Session, user: Employee, f: ReviewForm, comment: str | None, disagree: bool) -> ReviewForm:
    if user.id != f.employee_id:
        raise HTTPException(403, "Only the person reviewed acknowledges it")
    if f.status != "released":
        raise HTTPException(409, "Already acknowledged" if f.status == "acknowledged" else "Not released yet")
    comment = (comment or "").strip()
    if disagree and len(comment) < 10:
        raise _err("comment", "Tell HR what you disagree with, so they can look at it")
    f.ack_at, f.ack_comment, f.disagreed, f.status = datetime.utcnow(), comment[:2000] or None, bool(disagree), "acknowledged"
    if disagree:
        from app.services import helpdesk
        cat = _hr_category(db, user)
        if cat is None:
            raise HTTPException(409, "The helpdesk has no HR category: ask HR")
        label = label_of(f.template, f.final_rating)
        t = helpdesk.create(db, user, cat.id, f"I disagree with my review: {f.cycle.name}"[:150],
                            f"My final rating: {f.final_rating} ({label}).\n\n{comment}")
        f.ticket_id = t.id
    db.commit()
    return f


# ─────────────────────────────────────────────────────────────── the form, as each person sees it

def form_view(db: Session, f: ReviewForm, viewer: Employee, role: str) -> dict:
    c, t, e = f.cycle, f.template, f.employee
    done = f.status in DONE
    out = {**form_row(f, role), "role": role, "template": template_view(t),
           "cycle": {"id": c.id, "name": c.name, "status": c.status, "period_start": _iso(c.period_start),
                     "period_end": _iso(c.period_end), **{k: _iso(getattr(c, k)) for k in DATE_KEYS}}}
    mine = db.query(PeerRequest).filter(PeerRequest.form_id == f.id, PeerRequest.peer_id == viewer.id).first()
    out["my_peer_request"] = ({"id": mine.id, "status": mine.status, "ratings": mine.ratings or {}, "comment": mine.comment,
                               "can_answer": mine.status == "approved" and c.status in LIVE} if mine else None)
    if role == "peer":
        out["employee"] = {"id": e.id, "name": e.name, "designation": e.designation, "department": e.department}
        return out
    out["self"] = None
    if f.self_answers and (role == "self" or f.self_submitted_at):
        out["self"] = {**(f.self_answers or {}), "submitted_at": _iso(f.self_submitted_at)}
    out["data"] = data_panel(db, f)
    peers = db.query(PeerRequest).filter(PeerRequest.form_id == f.id).order_by(PeerRequest.id).all()
    if t.peer_feedback or peers:
        if role == "self":
            # who answered stays hidden; the grouped answers only once the review is released
            out["peers"] = {"nominated": [{"id": p.id, "peer": {"id": p.peer.id, "name": p.peer.name} if p.peer else None,
                                           "status": "waiting" if p.status == "nominated" else
                                           "not approved" if p.status == "rejected" else
                                           "declined" if p.status == "declined" else "asked"} for p in peers],
                            "summary": (peer_summary(f, peers, named=False) if done else
                                        {"shown": False, "released": False, "needed": MIN_PEERS_SHOWN}),
                            "max": MAX_PEERS}
        else:
            out["peers"] = {"summary": peer_summary(f, peers, named=True), "max": MAX_PEERS,
                            "nominated": [{"id": p.id, "peer": _person(p.peer), "status": p.status} for p in peers]}
    else:
        out["peers"] = None
    if role != "self" or done:
        ma = f.manager_answers or {}
        out["manager"] = {"comment": f.manager_comment, "answers": ma.get("answers") or {},
                          "submitted_at": _iso(f.manager_submitted_at)}
        if role != "self":
            out["manager"].update({"ratings": ma.get("ratings") or {}, "proposed_rating": f.proposed_rating,
                                   "potential": f.potential})
            out["scores"] = {"goals_pct": f.goals_pct, "goals_score": f.goals_score, "competency_score": f.competency_score,
                             "overall": f.overall_score,
                             "suggested": score(t, ma.get("ratings") or {}, f.goals_pct)["suggested"] if ma.get("ratings") else None,
                             "goals_weight": t.goals_weight, "competency_weight": 100 - (t.goals_weight or 0)}
            ch = db.query(CalibrationChange).filter(CalibrationChange.form_id == f.id).order_by(CalibrationChange.id).all()
            names = {x.id: x.name for x in db.query(Employee).filter(Employee.id.in_({x.changed_by for x in ch} - {None}))}
            out["calibration"] = [{"from_rating": x.from_rating, "to_rating": x.to_rating, "from_potential": x.from_potential,
                                   "to_potential": x.to_potential, "reason": x.reason, "by": names.get(x.changed_by),
                                   "at": _iso(x.created_at)} for x in ch]
    else:
        out["manager"] = None
    out["ack"] = ({"at": _iso(f.ack_at), "comment": f.ack_comment, "disagreed": f.disagreed, "ticket_id": f.ticket_id}
                  if f.ack_at else None)
    pip = (db.query(Pip).filter(Pip.employee_id == f.employee_id, Pip.status.in_(PIP_OPEN)).order_by(Pip.id.desc()).first())
    eff = f.final_rating if f.final_rating is not None else _effective(f)
    write_mgr = can_write_manager(db, viewer, f)
    out["pip"] = {"id": pip.id, "status": pip.status} if pip and (role != "self" or pip.status != "pending_hr") else None
    out["approval"] = approval_view(db, f) if role != "self" else None          # §78
    decides = decider_as(db, viewer, f)
    out["can"] = {
        "approve": decides is not None, "approve_as": decides, "versions": version_parts(db, viewer, f),
        "self_edit": role == "self" and f.status == "self" and c.status == "open",
        "nominate": role == "self" and t.peer_feedback and c.status == "open" and f.status in ("self", "manager"),
        "manager_edit": write_mgr and f.status in ("self", "manager") and c.status in LIVE,
        "approve_peers": write_mgr and c.status in LIVE,
        "acknowledge": role == "self" and f.status == "released",
        "calibrate": can_calibrate(db, viewer, f) and f.status == "ready" and c.status in LIVE,
        "start_pip": (write_mgr or is_hr(viewer)) and role != "self" and pip is None and f.status in ("ready", *DONE),
        "pip_suggested": eff is not None and eff <= 2 and pip is None and role != "self",
    }
    return out


# ─────────────────────────────────────────────────────────────── my page

def my_page(db: Session, user: Employee) -> dict:
    mine = (db.query(ReviewForm).join(ReviewCycle, ReviewCycle.id == ReviewForm.cycle_id)
            .filter(ReviewForm.employee_id == user.id, ReviewCycle.status != "draft", ReviewForm.status != "cancelled")
            .order_by(ReviewForm.id.desc()).limit(50).all())
    peers = (db.query(PeerRequest).filter(PeerRequest.peer_id == user.id, PeerRequest.status.in_(("approved", "answered")))
             .order_by(PeerRequest.id.desc()).limit(50).all())
    peer_rows = []
    for p in peers:
        f = p.form
        if f is None or f.cycle is None or (p.status == "approved" and f.cycle.status not in LIVE):
            continue
        peer_rows.append({"id": p.id, "form_id": f.id, "status": p.status, "employee": {"id": f.employee.id, "name": f.employee.name,
                          "designation": f.employee.designation}, "cycle": {"id": f.cycle.id, "name": f.cycle.name},
                          "due": _iso(f.cycle.peer_due or f.cycle.self_due or f.cycle.manager_due)})
    team = team_forms(db, user)
    my_pips = [pip_row(p) for p in db.query(Pip).filter(Pip.employee_id == user.id, Pip.status.in_(("active", "outcome_pending", "closed")))
               .order_by(Pip.id.desc()).limit(20)]
    return {"forms": [form_row(f, "self") for f in mine], "peer_requests": peer_rows, "team": team,
            "pips": my_pips, "team_pips": [pip_row(p) for p in team_pips(db, user)],
            "is_hr": is_hr(user), "is_manager": bool(team) or bool(_team(db, user))}


def team_forms(db: Session, user: Employee) -> list[dict]:
    direct = _team(db, user)
    conds = [ReviewForm.manager_id == user.id]
    if direct:
        conds += [ReviewForm.employee_id.in_(direct), ReviewForm.manager_id.in_(direct)]
    rows = (db.query(ReviewForm).join(ReviewCycle, ReviewCycle.id == ReviewForm.cycle_id)
            .filter(ReviewCycle.status.in_(("open", "calibration", "released")), ReviewForm.employee_id != user.id,
                    ReviewForm.status != "cancelled", or_(*conds))
            .order_by(ReviewForm.id.desc()).limit(500).all())
    out = []
    for f in rows:
        direct_report = f.manager_id == user.id or f.employee_id in direct
        out.append({**form_row(f, "manager" if direct_report else "skip"), "direct": direct_report,
                    "can_edit": direct_report and f.status in ("self", "manager") and f.cycle.status in LIVE})
    return out


def employee_ratings(db: Session, emp_id: int) -> list[dict]:
    rows = (db.query(ReviewForm).join(ReviewCycle, ReviewCycle.id == ReviewForm.cycle_id)
            .filter(ReviewForm.employee_id == emp_id, ReviewForm.status.in_(DONE), ReviewForm.final_rating.isnot(None))
            .order_by(ReviewCycle.period_end.desc()).limit(20).all())
    return [{"form_id": f.id, "cycle": {"id": f.cycle.id, "name": f.cycle.name, "period_end": _iso(f.cycle.period_end)},
             "final_rating": f.final_rating, "label": label_of(f.template, f.final_rating), "scale_max": scale_max(f.template),
             "potential": f.potential, "acknowledged": f.status == "acknowledged", "disagreed": f.disagreed} for f in rows]


def may_see_employee(db: Session, user: Employee, emp_id: int) -> bool:
    if user.id == emp_id or is_hr(user) or emp_id in _team(db, user):
        return True
    return _skip_level(db, user, emp_id, None)


# ─────────────────────────────────────────────────────────────── contract for other modules (15 D)

def released_cycles(db: Session) -> list[dict]:
    """[{id, name, period_end (a date)}], the latest first."""
    rows = (db.query(ReviewCycle).filter(ReviewCycle.status.in_(("released", "closed")))
            .order_by(ReviewCycle.period_end.desc(), ReviewCycle.id.desc()).all())
    return [{"id": c.id, "name": c.name, "period_end": c.period_end} for c in rows]


def final_ratings(db: Session, cycle_id: int | None = None) -> dict[int, int]:
    """{employee id: final rating 1-5} of a released cycle (the latest released when cycle_id is None)."""
    if cycle_id is None:
        latest = released_cycles(db)
        if not latest:
            return {}
        cycle_id = latest[0]["id"]
    c = db.get(ReviewCycle, cycle_id)
    if c is None or c.status not in ("released", "closed"):
        return {}
    return {f.employee_id: int(f.final_rating) for f in
            db.query(ReviewForm).filter(ReviewForm.cycle_id == cycle_id, ReviewForm.status.in_(DONE),
                                        ReviewForm.final_rating.isnot(None))}


# ─────────────────────────────────────────────────────────────── PIPs

def _pip(db: Session, pid: int) -> Pip:
    p = db.get(Pip, pid)
    if p is None or p.employee is None:
        raise HTTPException(404, "Plan not found")
    return p


def manages_pip(db: Session, user: Employee, p: Pip) -> bool:
    if user.id == p.employee_id:
        return False
    return p.manager_id == user.id or p.employee_id in _team(db, user) or (is_hr(user) and not p.manager_id)


def pip_role(db: Session, user: Employee, p: Pip) -> str | None:
    if user.id == p.employee_id:
        return "self" if p.status not in ("pending_hr", "rejected") else None
    if is_hr(user):
        return "hr"
    if manages_pip(db, user, p):
        return "manager"
    if _skip_level(db, user, p.employee_id, p.manager_id):
        return "skip"
    return None


def get_pip(db: Session, user: Employee, pid: int) -> tuple[Pip, str]:
    p = _pip(db, pid)
    role = pip_role(db, user, p)
    if role is None:
        raise HTTPException(404, "Plan not found")
    return p, role


def _clean_goals(goals) -> list[dict]:
    out = []
    for i, g in enumerate(goals or []):
        text = str((g or {}).get("text") if isinstance(g, dict) else g or "").strip()[:300]
        if text:
            if len(text) < 5:
                raise _err(f"goals.{i}", "Say what they need to reach")
            out.append({"text": text})
    if not out:
        raise _err("goals", "At least one goal to reach")
    if len(out) > 10:
        raise _err("goals", "At most 10 goals")
    return out


def start_pip(db: Session, user: Employee, emp_id: int, d: dict) -> Pip:
    emp = db.get(Employee, emp_id or 0)
    if emp is None or not emp.is_active:
        raise _err("employee_id", "Choose the person")
    if emp.id == user.id:
        raise HTTPException(403, "Not for yourself")
    if not (is_hr(user) or emp.id in _team(db, user)):
        raise HTTPException(403, "Their manager or HR starts a plan")
    if db.query(Pip.id).filter(Pip.employee_id == emp.id, Pip.status.in_(PIP_OPEN)).first():
        raise HTTPException(409, f"{emp.name} already has a plan in progress")
    reason = (d.get("reason") or "").strip()
    if len(reason) < 10:
        raise _err("reason", "Why the plan is needed: they will read this")
    goals = _clean_goals(d.get("goals"))
    try:
        length = int(d.get("length_days") or 0)
    except (TypeError, ValueError):
        length = 0
    if length not in PIP_LENGTHS:
        raise _err("length_days", "30, 60 or 90 days")
    form_id = d.get("form_id")
    if form_id:
        f = db.get(ReviewForm, form_id)
        if f is None or f.employee_id != emp.id:
            raise _err("form_id", "That review is not theirs")
    p = Pip(employee_id=emp.id, form_id=form_id or None, manager_id=emp.reporting_manager_id or (None if is_hr(user) else user.id),
            reason=reason[:3000], goals=goals, support=(d.get("support") or "").strip()[:2000] or None, length_days=length,
            status="pending_hr", checkins=[], created_by=user.id)
    db.add(p)
    db.commit()
    if is_hr(user):                                       # HR starting it is HR approving it
        return approve_pip(db, user, p, None)
    _tell(db, _hr_ids(db, emp.id), f"PIP to approve: {emp.name}", f"{length} days, started by {user.name}.",
          f"/performance/pips/{p.id}", user.id, category="approval")
    return p


def approve_pip(db: Session, hr: Employee, p: Pip, note: str | None) -> Pip:
    if not is_hr(hr):
        raise HTTPException(403, "HR approves a plan")
    if hr.id == p.employee_id:
        raise HTTPException(403, "Another HR person decides your own plan")
    if p.status != "pending_hr":
        raise HTTPException(409, f"This plan is {p.status.replace('_', ' ')}")
    today = date.today()
    p.status, p.start_date, p.end_date = "active", today, today + timedelta(days=p.length_days)
    p.hr_by, p.hr_at, p.hr_note = hr.id, datetime.utcnow(), (note or "").strip()[:500] or None
    db.commit()
    _tell(db, [p.manager_id, p.created_by], f"PIP approved: {p.employee.name}",
          f"From {_day(p.start_date)} to {_day(p.end_date)}; a check-in every 2 weeks.", f"/performance/pips/{p.id}", hr.id)
    _tell(db, [p.employee_id], "Your improvement plan",
          f"A {p.length_days}-day plan to help you reach your goals, with a check-in every 2 weeks.", f"/performance/pips/{p.id}", hr.id)
    _whatsapp(db, p.employee, f"a {p.length_days}-day performance improvement plan has started. Your manager will meet you every "
                              "2 weeks. You can see it in the HR app.")
    _audit(db, "pip_approved", hr.id, {"pip_id": p.id, "employee_id": p.employee_id})
    return p


def reject_pip(db: Session, hr: Employee, p: Pip, note: str | None) -> Pip:
    if not is_hr(hr):
        raise HTTPException(403, "HR decides a plan")
    if p.status != "pending_hr":
        raise HTTPException(409, f"This plan is {p.status.replace('_', ' ')}")
    note = (note or "").strip()
    if len(note) < 3:
        raise _err("note", "Say why, so the manager knows what to do instead")
    p.status, p.hr_by, p.hr_at, p.hr_note = "rejected", hr.id, datetime.utcnow(), note[:500]
    db.commit()
    _tell(db, [p.manager_id, p.created_by], f"PIP not approved: {p.employee.name}", note, f"/performance/pips/{p.id}", hr.id)
    return p


def next_checkin(p: Pip) -> date | None:
    if p.status != "active" or not p.start_date:
        return None
    n = len([x for x in p.checkins or [] if x.get("kind", "checkin") == "checkin"])
    d = p.start_date + timedelta(days=CHECKIN_DAYS * (n + 1))
    return d if d <= p.end_date else None


def add_checkin(db: Session, user: Employee, p: Pip, note: str | None, progress: str | None) -> Pip:
    if user.id == p.employee_id:
        raise HTTPException(403, "Your manager or another HR person records the check-ins on your own plan")
    if not manages_pip(db, user, p) and not is_hr(user):
        raise HTTPException(403, "The manager records the check-ins")
    if p.status != "active":
        raise HTTPException(409, "The plan is not running")
    note = (note or "").strip()
    if len(note) < 5:
        raise _err("note", "What you talked about and how it is going")
    if progress not in PIP_PROGRESS:
        raise _err("progress", "On track, at risk or off track")
    p.checkins = [*(p.checkins or []), {"kind": "checkin", "on": date.today().isoformat(), "note": note[:2000],
                                        "progress": progress, "by": user.id, "by_name": user.name}]
    db.commit()
    return p


def set_outcome(db: Session, user: Employee, p: Pip, outcome: str, note: str | None, extend_days: int | None = None) -> Pip:
    if user.id == p.employee_id:
        raise HTTPException(403, "Your manager or another HR person sets the outcome of your own plan")
    if not manages_pip(db, user, p) and not is_hr(user):
        raise HTTPException(403, "The manager sets the outcome")
    if p.status != "active":
        raise HTTPException(409, "The plan is not running")
    if outcome not in PIP_OUTCOMES:
        raise _err("outcome", "Successful, extended or not successful")
    note = (note or "").strip()
    if len(note) < 10:
        raise _err("note", "Say how it went: HR and the person read this")
    if outcome == "extended":
        try:
            extend_days = int(extend_days or 0)
        except (TypeError, ValueError):
            extend_days = 0
        if not 7 <= extend_days <= 90:
            raise _err("extend_days", "7 to 90 more days")
    p.outcome, p.outcome_note = outcome, note[:3000]
    p.outcome_extend_days = extend_days if outcome == "extended" else None
    p.status = "outcome_pending"
    db.commit()
    if is_hr(user):
        return decide_outcome(db, user, p, True, None)
    _tell(db, _hr_ids(db, p.employee_id), f"PIP outcome to approve: {p.employee.name}", OUTCOME_LABEL[outcome],
          f"/performance/pips/{p.id}", user.id, category="approval")
    return p


def decide_outcome(db: Session, hr: Employee, p: Pip, approve: bool, note: str | None) -> Pip:
    if not is_hr(hr):
        raise HTTPException(403, "HR approves the outcome")
    if hr.id == p.employee_id:
        raise HTTPException(403, "Another HR person decides your own plan")
    if p.status != "outcome_pending":
        raise HTTPException(409, "No outcome is waiting")
    note = (note or "").strip()
    if not approve:
        if len(note) < 3:
            raise _err("note", "Say why, so the manager can look at it again")
        p.checkins = [*(p.checkins or []), {"kind": "sent_back", "on": date.today().isoformat(), "note": note[:500],
                                            "by": hr.id, "by_name": hr.name, "outcome": p.outcome}]
        p.status, p.outcome, p.outcome_extend_days = "active", None, None
        db.commit()
        _tell(db, [p.manager_id], f"PIP outcome sent back: {p.employee.name}", note, f"/performance/pips/{p.id}", hr.id)
        return p
    p.hr_by, p.hr_at = hr.id, datetime.utcnow()
    if p.outcome == "extended":
        days = p.outcome_extend_days or 0
        p.checkins = [*(p.checkins or []), {"kind": "extended", "on": date.today().isoformat(), "note": p.outcome_note,
                                            "days": days, "by": hr.id, "by_name": hr.name}]
        p.end_date = (p.end_date or date.today()) + timedelta(days=days)
        p.extended_days = (p.extended_days or 0) + days
        p.status, p.outcome, p.outcome_extend_days = "active", None, None
        msg = f"Extended by {days} days, to {_day(p.end_date)}."
    else:
        p.status, p.closed_at = "closed", datetime.utcnow()
        msg = OUTCOME_LABEL[p.outcome] + "."
    db.commit()
    _tell(db, [p.manager_id, p.employee_id], f"Improvement plan: {OUTCOME_LABEL.get(p.outcome or 'extended')}", msg,
          f"/performance/pips/{p.id}", hr.id)
    _audit(db, "pip_outcome_approved", hr.id, {"pip_id": p.id, "employee_id": p.employee_id,
                                               "outcome": p.outcome or "extended"})
    return p


def pip_letter(db: Session, hr: Employee, p: Pip, request) -> int | None:
    """An optional PIP letter from the document templates (the warning letter, with the plan as its message)."""
    if not is_hr(hr):
        raise HTTPException(403, "HR makes the letter")
    if p.status not in ("active", "outcome_pending"):
        raise HTTPException(409, "The plan is not running")
    from app.models.document import Document
    from app.routers import documents
    goals = "; ".join(g["text"] for g in p.goals or [])
    message = (f"You are placed on a {p.length_days}-day performance improvement plan from {_day(p.start_date)} to "
               f"{_day(p.end_date)}. Why: {p.reason} Goals to reach: {goals}."
               + (f" Support: {p.support}." if p.support else "") + " Your manager will meet you every 2 weeks to review progress.")
    req = documents.DocumentRequest(employee_id=p.employee_id, document_type="warning_letter", message=message,
                                    subject="Performance improvement plan")
    documents.generate_document(req, request, db, hr)
    doc = (db.query(Document).filter(Document.employee_id == p.employee_id, Document.document_type == "warning_letter")
           .order_by(Document.id.desc()).first())
    if doc is not None:
        p.letter_document_id = doc.id
        db.commit()
    return p.letter_document_id


def exit_offer(db: Session, p: Pip, viewer: Employee) -> dict | None:
    """'Not successful' only OFFERS HR to open an exit case (the exit screen does it); nothing ends by itself."""
    if not (is_hr(viewer) and p.status == "closed" and p.outcome == "not_successful" and p.employee.is_active):
        return None
    from app.services import exits
    case = exits.open_case(db, p.employee_id)
    if case is not None:
        return {"open_exit_id": case.id}
    return {"employee_id": p.employee_id, "kind": "termination",
            "reason": f"Performance improvement plan not successful. {p.outcome_note or ''}".strip()[:2000],
            "suggested_last_day": _iso(date.today() + timedelta(days=exits.notice_for(db, p.employee)))}


def pip_row(p: Pip) -> dict:
    return {"id": p.id, "employee": _person(p.employee), "status": p.status, "length_days": p.length_days,
            "start_date": _iso(p.start_date), "end_date": _iso(p.end_date), "outcome": p.outcome,
            "next_checkin": _iso(next_checkin(p))}


def pip_view(db: Session, p: Pip, viewer: Employee, role: str) -> dict:
    mgr = db.get(Employee, p.manager_id) if p.manager_id else None
    write = manages_pip(db, viewer, p) or (is_hr(viewer) and viewer.id != p.employee_id)
    out = {**pip_row(p), "role": role, "reason": p.reason, "goals": p.goals or [], "support": p.support,
           "extended_days": p.extended_days, "checkins": p.checkins or [], "manager": _person(mgr),
           "outcome_note": p.outcome_note, "outcome_extend_days": p.outcome_extend_days,
           "hr_note": p.hr_note if role != "self" else None, "form_id": p.form_id,
           "letter_document_id": p.letter_document_id, "created_at": _iso(p.created_at)}
    out["can"] = {"approve": is_hr(viewer) and viewer.id != p.employee_id and p.status == "pending_hr",
                  "checkin": write and p.status == "active", "outcome": write and p.status == "active",
                  "decide_outcome": is_hr(viewer) and viewer.id != p.employee_id and p.status == "outcome_pending",
                  "letter": is_hr(viewer) and p.status in ("active", "outcome_pending")}
    out["exit_offer"] = exit_offer(db, p, viewer)
    return out


def team_pips(db: Session, user: Employee) -> list[Pip]:
    if is_hr(user):
        return db.query(Pip).filter(Pip.status.in_(PIP_OPEN), Pip.employee_id != user.id).order_by(Pip.id.desc()).limit(200).all()
    direct = _team(db, user)
    conds = [Pip.manager_id == user.id] + ([Pip.employee_id.in_(direct)] if direct else [])
    return (db.query(Pip).filter(or_(*conds), Pip.employee_id != user.id, Pip.status.in_((*PIP_OPEN, "closed")))
            .order_by(Pip.id.desc()).limit(200).all())


# ─────────────────────────────────────────────────────────────── the Inbox

def _item(kind: str, iid: str, title: str, subtitle: str, emp: Employee | None, created, overdue: bool, link: str,
          actions: list | None = None) -> dict:
    return {"kind": kind, "id": iid, "title": title, "subtitle": subtitle,
            "employee": {"id": emp.id, "name": emp.name, "employee_code": emp.employee_code} if emp else None,
            "created_at": _iso(created), "overdue": overdue, "link": link, "actions": actions or []}


def _decide_actions(base: str, note_required: bool = False) -> list[dict]:
    return [{"action": "approve", "method": "POST", "path": f"{base}/approve", "needs_note": False, "label": "Approve"},
            {"action": "reject", "method": "POST", "path": f"{base}/reject", "needs_note": True,
             "note_required": note_required, "label": "Reject"}]


def _stage_actions(fid: int) -> list[dict]:
    """§78: approve, or send back to the manager with a comment (the Inbox's reject)."""
    base = f"/api/performance/forms/{fid}"
    return [{"action": "approve", "method": "POST", "path": f"{base}/approve", "needs_note": False, "label": "Approve"},
            {"action": "reject", "method": "POST", "path": f"{base}/return", "needs_note": True, "note_required": True,
             "label": "Send back"}]


def inbox_items(db: Session, user: Employee) -> list[dict]:
    today = date.today()
    out: list[dict] = []
    hr = is_hr(user)
    live = {c.id: c for c in db.query(ReviewCycle).filter(ReviewCycle.status.in_((*LIVE, "released")))}
    if live:
        for f in db.query(ReviewForm).filter(ReviewForm.employee_id == user.id, ReviewForm.cycle_id.in_(live),
                                             ReviewForm.status.in_(("self", "released"))):
            c = live[f.cycle_id]
            if f.status == "self" and c.status == "open":
                out.append(_item("review", f"self-{f.id}", "Your self review", f"{c.name} · due {_day(c.self_due)}", user,
                                 f.created_at, bool(c.self_due and c.self_due < today), f"/performance/forms/{f.id}"))
            elif f.status == "released":
                out.append(_item("review", f"ack-{f.id}", "Your review is ready",
                                 f"{c.name} · see your rating and acknowledge it", user, f.released_at,
                                 bool(f.released_at and (datetime.utcnow() - f.released_at).days > 7), f"/performance/forms/{f.id}"))
        for p in db.query(PeerRequest).filter(PeerRequest.peer_id == user.id, PeerRequest.status == "approved"):
            f = p.form
            c = live.get(f.cycle_id) if f else None
            if c is None or c.status not in LIVE:
                continue
            due = c.peer_due or c.self_due or c.manager_due
            out.append(_item("review", f"peer-{p.id}", f"Feedback for {f.employee.name}", f"{c.name} · due {_day(due)} · anonymous",
                             f.employee, p.created_at, bool(due and due < today), f"/performance/forms/{f.id}"))
        team = _team(db, user)
        conds = [ReviewForm.manager_id == user.id] + ([ReviewForm.employee_id.in_(team)] if team else [])
        if hr:
            conds.append(ReviewForm.manager_id.is_(None))
        live_ids = [cid for cid, c in live.items() if c.status in LIVE]
        if live_ids:
            for f in (db.query(ReviewForm).filter(ReviewForm.cycle_id.in_(live_ids), ReviewForm.status.in_(("self", "manager")),
                                                  ReviewForm.employee_id != user.id, or_(*conds)).limit(500)):
                c = live[f.cycle_id]
                if f.status == "self" and c.self_due and today <= c.self_due:
                    continue                      # their self review first
                out.append(_item("review", f"mgr-{f.id}", f"Review {f.employee.name}", f"{c.name} · due {_day(c.manager_due)}"
                                 + (" · self review in" if f.self_submitted_at else ""), f.employee, f.self_submitted_at or f.created_at,
                                 c.manager_due < today, f"/performance/forms/{f.id}"))
            waiting = (db.query(ReviewForm).options(joinedload(ReviewForm.employee))
                       .filter(ReviewForm.cycle_id.in_(live_ids), ReviewForm.status == "approval",
                               ReviewForm.employee_id != user.id).limit(500).all())
            pp = _People(db, waiting) if waiting else None
            for f in waiting:
                if not is_approver(db, user, f, pp):        # §78: the current stage's approvers
                    continue
                st, since = current_stage(f), _since(f)
                out.append(_item("review", f"appr-{f.id}", f"Approve review: {f.employee.name}",
                                 f"{live[f.cycle_id].name} · {st['name']} (stage {f.approval_step} of "
                                 f"{len(current_stages(f))})", f.employee, since or f.manager_submitted_at,
                                 bool(since and (datetime.utcnow() - since).days >= APPROVAL_REMIND_DAYS),
                                 f"/performance/forms/{f.id}", _stage_actions(f.id)))
            pconds = [ReviewForm.manager_id == user.id] + ([ReviewForm.employee_id.in_(team)] if team else [])
            if hr:
                pconds.append(ReviewForm.manager_id.is_(None))
            for p in (db.query(PeerRequest).join(ReviewForm, ReviewForm.id == PeerRequest.form_id)
                      .filter(PeerRequest.status == "nominated", ReviewForm.cycle_id.in_(live_ids),
                              ReviewForm.employee_id != user.id, or_(*pconds)).limit(300)):
                f = p.form
                out.append(_item("review", f"nom-{p.id}", f"Peer for {f.employee.name}: {p.peer.name if p.peer else ''}",
                                 f"{live[f.cycle_id].name} · they chose this colleague", f.employee, p.created_at, False,
                                 f"/performance/forms/{f.id}", _decide_actions(f"/api/performance/peers/{p.id}")))
        if hr:
            for c in live.values():
                if c.status not in LIVE or not c.calibration_due or (c.calibration_due - today).days > 7:
                    continue
                n = db.query(ReviewForm).filter(ReviewForm.cycle_id == c.id, ReviewForm.status != "cancelled").count()
                ready = db.query(ReviewForm).filter(ReviewForm.cycle_id == c.id, ReviewForm.status == "ready").count()
                out.append(_item("review", f"cal-{c.id}", f"Calibrate: {c.name}", f"{ready} of {n} reviews ready · due {_day(c.calibration_due)}",
                                 None, c.launched_at, c.calibration_due < today, f"/performance/cycles/{c.id}?tab=calibration"))
    # PIPs
    if hr:
        for p in db.query(Pip).filter(Pip.status.in_(("pending_hr", "outcome_pending")), Pip.employee_id != user.id).limit(200):
            if p.status == "pending_hr":
                out.append(_item("pip", f"pip-{p.id}", f"PIP to approve: {p.employee.name}",
                                 f"{p.length_days} days · {len(p.goals or [])} goal(s)", p.employee, p.created_at,
                                 (datetime.utcnow() - p.created_at).days >= 2, f"/performance/pips/{p.id}",
                                 _decide_actions(f"/api/performance/pips/{p.id}", note_required=True)))
            else:
                out.append(_item("pip", f"pipout-{p.id}", f"PIP outcome: {p.employee.name}",
                                 OUTCOME_LABEL.get(p.outcome, p.outcome or "") + (f" · +{p.outcome_extend_days} days"
                                                                                 if p.outcome == "extended" else ""),
                                 p.employee, p.hr_at or p.created_at, False, f"/performance/pips/{p.id}",
                                 _decide_actions(f"/api/performance/pips/{p.id}/outcome", note_required=True)))
    mine = _team(db, user)
    # Stage 4: whose PIPs, in SQL (before the limit)
    pip_conds = [Pip.manager_id == user.id] + ([Pip.employee_id.in_(sorted(mine))] if mine else [])
    if hr:
        pip_conds.append(Pip.manager_id.is_(None))
    for p in db.query(Pip).filter(Pip.status == "active", Pip.employee_id != user.id, or_(*pip_conds)).limit(500):
        if not (p.manager_id == user.id or p.employee_id in mine or (hr and not p.manager_id)):
            continue
        nxt = next_checkin(p)
        if p.end_date and p.end_date <= today:
            out.append(_item("pip", f"pipend-{p.id}", f"PIP ends: {p.employee.name}", f"Set the outcome · ended {_day(p.end_date)}",
                             p.employee, p.hr_at or p.created_at, p.end_date < today, f"/performance/pips/{p.id}"))
        elif nxt and nxt <= today:
            out.append(_item("pip", f"checkin-{p.id}", f"PIP check-in: {p.employee.name}", f"Due {_day(nxt)}", p.employee,
                             p.hr_at or p.created_at, nxt < today, f"/performance/pips/{p.id}"))
    return out


# ─────────────────────────────────────────────────────────────── reminders

def _levels(due: date | None, today: date, escalate: bool = False) -> list[int]:
    """1: 3 days before; 2: on the day; 10 + n: n weeks late (weekly after); 99: the escalation (once overdue)."""
    if due is None:
        return []
    d = (today - due).days
    out = []
    if -3 <= d <= -1:
        out.append(1)
    elif d == 0:
        out.append(2)
    elif d >= 7:
        out.append(10 + d // 7)
    if escalate and d >= 1:
        out.append(99)
    return out


def _once(db: Session, kind: str, item_id: int, level: int) -> bool:
    """True the first time (kind, item, level) is seen: approval_reminders keeps it."""
    from app.models.workflow import ApprovalReminder
    if db.query(ApprovalReminder.id).filter(ApprovalReminder.kind == kind, ApprovalReminder.item_id == item_id,
                                            ApprovalReminder.level == level).first():
        return False
    db.add(ApprovalReminder(kind=kind, item_id=item_id, level=level))
    db.flush()
    return True


def _when(due: date, today: date) -> str:
    d = (due - today).days
    return "today" if d == 0 else f"in {d} days" if d > 0 else f"{-d} days late"


def run_daily(db: Session, today: date | None = None) -> dict:
    from app.services.notification_service import notify
    today = today or date.today()
    out = {"reminders": 0, "escalations": 0}
    cycles = db.query(ReviewCycle).filter(ReviewCycle.status.in_((*LIVE, "released"))).all()
    hr_ids = None
    for c in cycles:
        forms = db.query(ReviewForm).filter(ReviewForm.cycle_id == c.id).all()
        for f in forms:
            e = f.employee
            if e is None or not e.is_active:
                continue
            link = f"/performance/forms/{f.id}"
            if c.status == "open" and f.status == "self":
                for lvl in _levels(c.self_due, today):
                    if _once(db, "perf_self", f.id, lvl):
                        notify(db, e.id, title=f"Self review due {_when(c.self_due, today)}", message=c.name,
                               category="task", link=link, commit=False)
                        _whatsapp(db, e, f"your self review for {c.name} is due {_when(c.self_due, today)}. Please fill it in.")
                        out["reminders"] += 1
            if c.status in LIVE and f.status in ("self", "manager"):
                mgr = db.get(Employee, f.manager_id) if f.manager_id else None
                for lvl in _levels(c.manager_due, today, escalate=True):
                    if not _once(db, "perf_mgr", f.id, lvl):
                        continue
                    if lvl == 99:
                        boss = mgr.reporting_manager_id if mgr else None
                        if hr_ids is None:
                            hr_ids = _hr_ids(db)
                        for pid in ([boss] if boss else hr_ids):
                            notify(db, pid, title=f"Review overdue: {e.name}", category="task", link=link, commit=False,
                                   message=f"{mgr.name if mgr else 'No manager'} hasn't reviewed {e.name} ({c.name}, "
                                           f"due {_day(c.manager_due)}).")
                        out["escalations"] += 1
                    else:
                        if hr_ids is None:
                            hr_ids = _hr_ids(db)
                        for pid in ([mgr.id] if mgr else hr_ids):
                            notify(db, pid, title=f"Review {e.name}: due {_when(c.manager_due, today)}", message=c.name,
                                   category="task", link=link, commit=False)
                        out["reminders"] += 1
            since = _since(f) if c.status in LIVE and f.status == "approval" else None
            if since and (today - since.date()).days >= APPROVAL_REMIND_DAYS and \
                    _once(db, "perf_appr", f.id, _round(f) * 10 + (f.approval_step or 0)):   # §78: once per stage
                st = current_stage(f)
                for pid in stage_approvers(db, f, st):
                    notify(db, pid, title=f"Review to approve: {e.name}", message=f"{c.name} · {st['name'] if st else ''}",
                           category="task", link=link, commit=False)
                out["reminders"] += 1
            if f.status == "released" and f.released_at:
                for lvl in _levels(f.released_at.date() + timedelta(days=7), today):
                    if _once(db, "perf_ack", f.id, lvl):
                        notify(db, e.id, title="Please acknowledge your review", message=c.name, category="task",
                               link=link, commit=False)
                        out["reminders"] += 1
        if c.status in LIVE:
            due = c.peer_due or c.self_due or c.manager_due
            for p in db.query(PeerRequest).join(ReviewForm, ReviewForm.id == PeerRequest.form_id).filter(
                    ReviewForm.cycle_id == c.id, PeerRequest.status == "approved"):
                for lvl in _levels(due, today):
                    if _once(db, "perf_peer", p.id, lvl):
                        notify(db, p.peer_id, title=f"Feedback for {p.form.employee.name}: due {_when(due, today)}",
                               message=c.name, category="task", link=f"/performance/forms/{p.form_id}", commit=False)
                        out["reminders"] += 1
            for lvl in _levels(c.calibration_due, today):
                if _once(db, "perf_cal", c.id, lvl):
                    if hr_ids is None:
                        hr_ids = _hr_ids(db)
                    for pid in hr_ids:
                        notify(db, pid, title=f"Calibration due {_when(c.calibration_due, today)}", message=c.name,
                               category="task", link=f"/performance/cycles/{c.id}?tab=calibration", commit=False)
                    out["reminders"] += 1
    for p in db.query(Pip).filter(Pip.status == "active").all():
        nxt = next_checkin(p)
        if nxt and nxt <= today:
            n = len([x for x in p.checkins or [] if x.get("kind", "checkin") == "checkin"]) + 1
            if _once(db, "pip_checkin", p.id, n):
                if hr_ids is None:
                    hr_ids = _hr_ids(db)
                for pid in ([p.manager_id] if p.manager_id else hr_ids):
                    notify(db, pid, title=f"PIP check-in due: {p.employee.name}", message=f"Check-in {n}, due {_day(nxt)}.",
                           category="task", link=f"/performance/pips/{p.id}", commit=False)
                out["reminders"] += 1
        if p.end_date and p.end_date <= today and _once(db, "pip_checkin", p.id, 900):
            for pid in ([p.manager_id] if p.manager_id else (hr_ids or _hr_ids(db))):
                notify(db, pid, title=f"PIP ended: {p.employee.name}", message="Set the outcome.", category="task",
                       link=f"/performance/pips/{p.id}", commit=False)
            out["reminders"] += 1
    db.commit()
    return out


# ─────────────────────────────────────────────────────────────── the Excel report

def export(db: Session, c: ReviewCycle) -> bytes:
    from app.services.excel import Book
    view = cycle_view(db, c, with_forms=True)
    tpl = c.template
    book = Book()
    book.sheet("Reviews", ["Code", "Name", "Department", "Type", "Manager", "Status", "Self done", "Manager done", "Goals %",
                           "Overall score", "Proposed", "Calibrated", "Final", "Final label", "Potential"],
               [[(r["employee"] or {}).get("employee_code"), (r["employee"] or {}).get("name"), (r["employee"] or {}).get("department"),
                 "Shop floor" if r["worker"] else "Staff", (r.get("manager") or {}).get("name"), r["status_label"],
                 "Yes" if r["self_done"] else "No", "Yes" if r["manager_done"] else "No",
                 db.get(ReviewForm, r["id"]).goals_pct, r["overall_score"], r["proposed_rating"], r["calibrated_rating"],
                 r["final_rating"], label_of(tpl, r["final_rating"]), r["potential"]] for r in view["forms"]],
               note=f"{c.name}: {c.period_start:%d %b %Y} to {c.period_end:%d %b %Y}")
    book.sheet("Completion", ["Department", "People", "Self reviews done", "Manager reviews done", "Released", "Acknowledged"],
               [[d["department"], d["total"], d["self_done"], d["manager_done"], d["released"], d["acknowledged"]]
                for d in view["by_department"]])
    hr = Employee(role="admin")
    cal = calibration_view(db, hr, c)
    book.sheet("Distribution", ["Rating", "Label", "People", "%", "Guideline %"],
               [[x["rating"], x["label"], x["count"], x["pct"], x["guideline"]] for x in cal["distribution"]])
    book.sheet("9-box", ["Potential", "Performance", "People"],
               [[k.split("-")[0], k.split("-")[1], ", ".join(p["name"] for p in v)] for k, v in cal["nine_box"].items()])
    return book.bytes()
