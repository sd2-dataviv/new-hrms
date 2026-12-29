"""
Phase 11 A: the journeys engine.

  seed_defaults(db)                     the starter templates, once (HR edits / copies them)
  pick_template(db, kind, person)       the active template whose conditions fit best
  start(db, kind, person, anchor, ...)  a journey: one task per step, due anchor + offset,
                                        assignee resolved from the step's owner
  complete / skip / reopen / reassign   a task, with the checks of its type
  run_daily(db, today)                  automatic steps on their day, a reminder on the due
                                        day, an escalation once overdue (each once)
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.app_setting import AppSetting
from app.models.employee import Employee
from app.models.journey import (AUTO_TYPES, KINDS, OWNERS, ROLE_OWNERS, STEP_TYPES, Journey, JourneyOwner,
                                JourneyStep, JourneyTask, JourneyTemplate)

log = logging.getLogger(__name__)
SEEDED_KEY = "journey_templates_seeded"
CONDITION_KEYS = ("entity_id", "location_id", "department", "employment_type", "pay_basis", "country", "site_type",
                  "grade_id")                                   # Phase 5: a template per grade too
GULF = ["AE", "SA", "QA", "KW", "OM", "BH"]
PPE_KIT = [{"item": "Safety helmet"}, {"item": "Safety shoes"}, {"item": "Gloves"}, {"item": "Ear plugs"},
           {"item": "Reflective vest"}]


def _s(title, owner, offset, type_="checklist", required=True, help_=None, **config):
    return {"title": title, "owner": owner, "offset_days": offset, "type": type_, "required": required,
            "help": help_, "config": config}


INDUCTION = _s("Safety induction: watch and accept", "employee", 0, "acknowledge",
               help_="Before the first shift. Watch the video with the safety officer, then accept.",
               text="I have done the safety induction. I will wear my PPE and follow the site's safety rules.",
               induction=True)        # Phase 11 D: a first punch before this is accepted is flagged
DEFAULT_TEMPLATES = [
    {"kind": "onboarding", "name": "India factory worker",
     "conditions": {"pay_basis": ["daily", "hourly", "piece"], "employment_type": ["full_time", "part_time"]},
     "description": "Daily, hourly and piece-rate workers at an Indian plant.",
     "steps": [
         _s("Add to the punch devices and the face cameras", "it", -7,
            help_="The face photos from pre-boarding are enrolled automatically on Day 1; check the site's devices."),
         _s("ID card and locker", "admin", -5),
         _s("Prepare the PPE kit", "stores", -3, "issue_ppe", items=PPE_KIT),
         _s("Choose a buddy and plan the first day", "manager", -3),
         _s("Welcome message on WhatsApp", "hr", 0, "whatsapp",
            message="welcome to the team! Please come to the main gate 30 minutes before your shift with your ID."),
         INDUCTION,
         _s("Check the original ID documents", "hr", 0),
         _s("Tell the company's IT systems", "it", 0, "webhook", required=False),
         _s("First-week check-in", "manager", 7),
         _s("30-day review", "manager", 30)]},
    {"kind": "onboarding", "name": "India staff", "conditions": {},
     "description": "Monthly-paid staff, and anyone no other template fits.",
     "steps": [
         _s("Email and system accounts", "it", -5, "webhook", required=False,
            help_="Sends the joiner's details to the company's IT (Integrations -> Webhooks)."),
         _s("Laptop or desk", "it", -3, "issue_asset"),
         _s("ID card", "admin", -3),
         _s("Choose a buddy and plan the first week", "manager", -3),
         _s("Welcome message on WhatsApp", "hr", 0, "whatsapp", required=False,
            message="welcome aboard! We look forward to seeing you today."),
         _s("Read and accept the company policies", "employee", 0, "acknowledge",
            text="I have read the HR policies and the code of conduct."),
         _s("First-week check-in", "buddy", 7),
         _s("30-day review", "manager", 30)]},
    {"kind": "onboarding", "name": "Gulf worker", "conditions": {"country": GULF},
     "description": "Workers at a site in the UAE, Saudi Arabia, Qatar, Kuwait, Oman or Bahrain.",
     "steps": [
         _s("Entry permit / work visa", "hr", -21),
         _s("Medical fitness test", "hr", -7),
         _s("Accommodation and transport", "admin", -3),
         _s("Prepare the PPE kit", "stores", -3, "issue_ppe", items=PPE_KIT),
         _s("Welcome message on WhatsApp", "hr", 0, "whatsapp", required=False,
            message="welcome! The bus picks you up from the accommodation 45 minutes before your shift."),
         INDUCTION,
         _s("Emirates ID / Iqama / QID biometrics", "hr", 3),
         _s("Labour card / work permit issued", "hr", 14, "upload",
            help_="Upload the issued card; its expiry is tracked under the employee's documents."),
         _s("30-day review", "manager", 30)]},
    {"kind": "onboarding", "name": "Contractor", "conditions": {"employment_type": "contract"},
     "description": "Agency and contract workers: the short version.",
     "steps": [
         _s("Gate pass", "admin", -2),
         _s("Issue PPE", "stores", 0, "issue_ppe", items=PPE_KIT[:3]),
         INDUCTION]},
]


# ─────────────────────────────────────────────────────────────── templates

def seed_defaults(db: Session) -> None:
    if db.get(AppSetting, SEEDED_KEY) is not None:
        return
    for t in DEFAULT_TEMPLATES:
        tpl = JourneyTemplate(kind=t["kind"], name=t["name"], description=t["description"], conditions=t["conditions"])
        tpl.steps = [JourneyStep(sort=(i + 1) * 10, **s) for i, s in enumerate(t["steps"])]
        db.add(tpl)
    db.add(AppSetting(key=SEEDED_KEY, value=json.dumps(True)))
    db.commit()


def _is_candidate(person) -> bool:
    from app.models.candidate import Candidate
    return isinstance(person, Candidate)


def facts(db: Session, person) -> dict:
    """What a template's conditions look at, for an employee or a joiner (Phase 11 C)."""
    from app.services import location_service, office_mode, org_scope
    if _is_candidate(person):
        loc = person.location
        ent = org_scope.entity_of_location(db, loc)
    else:
        loc = location_service.location_for(db, person)
        ent = org_scope.entity_of(db, person)
    return {"entity_id": ent.id if ent else None, "location_id": loc.id if loc else None,
            "department": person.department, "employment_type": person.employment_type,
            "pay_basis": person.pay_basis or "monthly", "country": ent.country if ent else None,
            "site_type": office_mode.site_type(loc, ent),       # 48 B6
            "grade_id": getattr(person, "grade_id", None)}      # Phase 5


def fits(conditions: dict, f: dict) -> bool:
    for k, want in (conditions or {}).items():
        if k not in CONDITION_KEYS or want in (None, "", []):
            continue
        wants = want if isinstance(want, list) else [want]
        have = f.get(k)
        if not any(str(w).lower() == str(have).lower() for w in wants):
            return False
    return True


def specificity(conditions: dict) -> int:
    return sum(1 for k, v in (conditions or {}).items() if k in CONDITION_KEYS and v not in (None, "", []))


def pick_template(db: Session, kind: str, person: Employee) -> JourneyTemplate | None:
    seed_defaults(db)
    f = facts(db, person)
    best = [t for t in db.query(JourneyTemplate).filter(JourneyTemplate.kind == kind, JourneyTemplate.is_active == True)  # noqa: E712
            .order_by(JourneyTemplate.id) if fits(t.conditions, f)]
    return max(best, key=lambda t: specificity(t.conditions), default=None)


# ─────────────────────────────────────────────────────────────── people

def hr_heads(db: Session) -> list[Employee]:
    return db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True).all()  # noqa: E712


def hr_for(db: Session, emp: Employee | None, cache: dict | None = None) -> list[int]:
    """The HR whose companies cover this person (all HR for a joiner not yet an employee)."""
    from app.services import org_scope
    if emp is None:
        return [h.id for h in hr_heads(db)]
    if cache is not None and emp.id in cache:
        return cache[emp.id]
    ids = org_scope.hr_covering(db, emp)
    if cache is not None:
        cache[emp.id] = ids
    return ids


def resolve(db: Session, owner: str, person: Employee | None, journey: Journey) -> int | None:
    """Who does an `owner` step for this person. None: HR's shared queue."""
    if person is None:
        return None
    if owner == "employee":
        return None if _is_candidate(person) else person.id        # a joiner's own steps wait for Day 1
    if owner == "manager":
        return person.reporting_manager_id
    if owner == "buddy":
        return journey.buddy_id or person.reporting_manager_id
    if owner in ROLE_OWNERS:
        rows = db.query(JourneyOwner).filter(JourneyOwner.owner == owner).all()
        site = next((r for r in rows if r.location_id and r.location_id == person.location_id), None)
        anywhere = next((r for r in rows if r.location_id is None), None)
        pick = site or anywhere
        return pick.person_id if pick else None
    return None                                                     # hr, candidate


# ─────────────────────────────────────────────────────────────── journeys

def fits_step(step, exit_kind: str | None = None, grade_id: int | None = None, level: int | None = None) -> bool:
    """A step only for some exit kinds (config.exit_kinds, 69), some grades (config.grade_ids, Phase 5) or a grade
    level and above (config.min_level, §80); none set: everyone. A grade or level rule skips a person without one."""
    c = step.config or {}
    kinds, grades = c.get("exit_kinds") or [], c.get("grade_ids") or []
    floor = c.get("min_level")
    return ((not exit_kind or not kinds or exit_kind in kinds) and (not grades or grade_id in grades)
            and (floor is None or (level is not None and level >= floor)))


def grade_level(db: Session, grade_id: int | None) -> int | None:
    """§80: the person's grade level (None without a grade or a level)."""
    if not grade_id:
        return None
    from app.models.job import PayGrade
    g = db.get(PayGrade, grade_id)
    return g.level if g is not None else None


def _assignee(db: Session, s, person, j: Journey) -> int | None:
    """Who does it; a meeting with a named host is theirs (Phase 5)."""
    if s.type == "meeting" and (s.config or {}).get("host_id"):
        return int(s.config["host_id"])
    return resolve(db, s.owner, person, j)


def _task(db: Session, s: JourneyStep, anchor: date, person, j: Journey) -> JourneyTask:
    return JourneyTask(step_id=s.id, sort=s.sort, title=s.title, owner=s.owner, type=s.type,
                       required=s.required, help=s.help, config=dict(s.config or {}),
                       offset_days=s.offset_days, due_date=_due(anchor, s.offset_days),
                       assignee_id=_assignee(db, s, person, j))


def add_steps(db: Session, j: Journey, keep=None, exit_kind: str | None = None) -> int:
    """69: the template's steps the journey does not have yet (a confidential exit after its release; Phase 5: a
    grade that now fits)."""
    t = db.get(JourneyTemplate, j.template_id) if j.template_id else None
    if t is None:
        return 0
    have = {x.step_id for x in j.tasks}
    person = j.employee or j.candidate
    grade = getattr(person, "grade_id", None)
    level = grade_level(db, grade)
    n = 0
    for s in t.steps:
        if s.id not in have and fits_step(s, exit_kind, grade, level) and (keep is None or keep(s)):
            j.tasks.append(_task(db, s, j.anchor_date, person, j))
            n += 1
    return n


def refit(db: Session, j: Journey, by: int | None = None) -> dict:
    """Phase 5: after the person's grade changed, the steps that now fit come and open ones that no longer fit are
    skipped ("No longer applies (grade changed)"); done steps stay. The caller commits."""
    if j.status != "active" or j.kind not in ("preboarding", "onboarding"):
        return {"added": 0, "skipped": 0}
    added = add_steps(db, j)
    steps = {s.id: s for s in (db.get(JourneyTemplate, j.template_id).steps if j.template_id else [])}
    grade = getattr(j.employee or j.candidate, "grade_id", None)
    level = grade_level(db, grade)
    skipped = 0
    for t in j.tasks:
        s = steps.get(t.step_id)
        if t.status in ("open", "blocked") and s is not None and not fits_step(s, None, grade, level):
            t.status, t.done_at, t.done_by, t.note = "skipped", datetime.utcnow(), by, "No longer applies (grade changed)"
            skipped += 1
    if added or skipped:
        from app.services.audit_service import log_action
        db.flush()
        log_action(db, "journey_refit", by, {"journey_id": j.id, "added": added, "skipped": skipped},
                   resource_type="journey", resource_id=j.id)
    return {"added": added, "skipped": skipped}


def start(db: Session, kind: str, person: Employee, anchor: date, template: JourneyTemplate | None = None,
          buddy_id: int | None = None, created_by: int | None = None, note: str | None = None,
          commit: bool = True, exit_kind: str | None = None, keep=None) -> Journey:
    if kind not in KINDS:
        raise HTTPException(400, f"Unknown journey kind {kind}")
    cand = _is_candidate(person)
    who = Journey.candidate_id if cand else Journey.employee_id
    if db.query(Journey.id).filter(who == person.id, Journey.kind == kind, Journey.status == "active").first():
        raise HTTPException(409, f"{person.name} already has an active {kind} journey")
    template = template or pick_template(db, kind, person)
    if template is None:
        raise HTTPException(404, f"No active {kind} template fits {person.name}; add one under Journeys")
    if template.kind != kind:
        raise HTTPException(400, f"That template is for {template.kind}, not {kind}")
    j = Journey(kind=kind, template_id=template.id, template_name=template.name,
                employee_id=None if cand else person.id, candidate_id=person.id if cand else None,
                buddy_id=buddy_id, anchor_date=anchor, note=note, created_by=created_by)
    db.add(j)
    grade = getattr(person, "grade_id", None)
    level = grade_level(db, grade)
    for s in template.steps:
        if fits_step(s, exit_kind, grade, level) and (keep is None or keep(s)):
            j.tasks.append(_task(db, s, anchor, person, j))
    if commit:
        db.commit()
        db.refresh(j)
    return j


def _due(anchor: date, offset_days: int) -> date:
    """A step is never due before the day it is set: a journey started on (or after) the joining
    day gives the earlier steps today, not "5 days late" and an escalation on day one."""
    return max(anchor + timedelta(days=offset_days), date.today())


def reschedule(db: Session, j: Journey, anchor: date) -> None:
    j.anchor_date = anchor
    for t in j.tasks:
        if t.status in ("open", "blocked"):
            t.due_date = _due(anchor, t.offset_days)
            t.reminded = 0


def reassign_owners(db: Session, j: Journey) -> None:
    """After the buddy / manager / an owner changes: open tasks follow (a meeting's named host stays)."""
    for t in j.tasks:
        if t.status == "open":
            t.assignee_id = _assignee(db, t, j.employee or j.candidate, j)


def move(db: Session, t: JourneyTask, user: Employee, due: date) -> JourneyTask:
    """Phase 5: a meeting moves to another day (open again when it was marked)."""
    if t.type != "meeting":
        raise HTTPException(409, "Only a meeting moves to another day")
    if not can_act(db, user, t):
        raise HTTPException(403, "This task is someone else's")
    if t.journey.status not in ("active", "completed"):
        raise HTTPException(409, f"This journey is {t.journey.status}")
    if due < date.today():
        raise HTTPException(422, [{"loc": ["body", "due_date"], "msg": "Today or a later day", "type": "value_error"}])
    if t.status == "done" and (t.evidence or {}).get("attended") is True:
        raise HTTPException(409, "This meeting was attended: reopen it first to move it")
    t.due_date, t.status, t.done_at, t.done_by, t.reminded = due, "open", None, None, 0
    t.offset_days = (due - t.journey.anchor_date).days       # it keeps its new day when the joining day moves
    t.evidence = None
    if t.journey.status == "completed":
        t.journey.status, t.journey.completed_at = "active", None
    db.commit()
    return t


def _maybe_finish(db: Session, j: Journey) -> bool:
    """Complete once no task is left open (an optional one can be skipped by its owner;
    a required one only by HR)."""
    if j.status == "active" and j.tasks and all(t.status in ("done", "skipped") for t in j.tasks):
        j.status, j.completed_at = "completed", datetime.utcnow()
        return True
    return False


# ─────────────────────────────────────────────────────────────── tasks

def can_act(db: Session, user: Employee, t: JourneyTask) -> bool:
    if user.role == "admin" or t.assignee_id == user.id:
        return True
    person = t.journey.employee
    if person is None:
        c = t.journey.candidate                                     # before Day 1: the joiner's manager / buddy
        if c is None or t.owner not in ("manager", "buddy"):
            return False
        if user.id in (c.reporting_manager_id, t.journey.buddy_id):
            return True
        from app.services.workflow import delegates_of
        return bool(c.reporting_manager_id) and user.id in delegates_of(db, c.reporting_manager_id)
    if t.owner in ("manager", "buddy") and person.reporting_manager_id is not None:
        from app.core.dependencies import is_manager_of
        return is_manager_of(user, person.id, db)                   # incl. a stand-in (Phase 10 C)
    return t.owner == "employee" and person.id == user.id


def _ensure(db, user, t, open_only=True):
    if not can_act(db, user, t):
        raise HTTPException(403, "This task is someone else's")
    if t.journey.status != "active":
        raise HTTPException(409, f"This journey is {t.journey.status}")
    if open_only and t.status not in ("open", "blocked"):
        raise HTTPException(409, f"This task is already {t.status}")


def complete(db: Session, t: JourneyTask, user: Employee | None, note: str | None = None,
             values: dict | None = None) -> JourneyTask:
    """Mark a task done, doing what its type needs. `user` None: the system."""
    if user is not None:
        _ensure(db, user, t)
    values = values or {}
    person = t.journey.employee
    evidence = dict(t.evidence or {})
    if t.type == "form":
        from app.services import custom_fields
        keys = list((t.config or {}).get("fields") or [])
        missing = [k for k in keys if values.get(k) in (None, "")]
        if missing:
            raise HTTPException(422, [{"loc": ["body", "values", k], "msg": "Required", "type": "missing"} for k in missing])
        if person is not None and keys:
            person.custom = custom_fields.clean(db, {k: values[k] for k in keys}, person.custom or {}) or None
        evidence["values"] = {k: values.get(k) for k in keys}
    elif t.type == "upload":
        if not evidence.get("file"):
            raise HTTPException(409, "Upload the file first")
    elif t.type == "acknowledge":
        if person is None and t.owner == "employee":
            raise HTTPException(409, "The joiner accepts this themselves, once they have joined")
        if user is not None and person is not None and t.owner == "employee" and user.id != person.id:
            raise HTTPException(403, f"Only {person.name} can accept this")
        evidence["accepted"] = {"text": (t.config or {}).get("text"), "at": datetime.utcnow().isoformat()}
    elif t.type == "issue_ppe":
        sizes = values.get("sizes") or {}
        if person is None:                                          # prepared now, issued on Day 1 (11 D)
            evidence["prepared"] = [{"item": str(i.get("item") or "")[:60],
                                     "size": str(sizes.get(i.get("item")) or i.get("size") or "")[:20] or None,
                                     "quantity": int(i.get("quantity") or 1)}
                                    for i in (t.config or {}).get("items") or [] if i.get("item")]
            evidence["issue_on_day_1"] = True
            t.evidence = evidence
            t.status, t.done_at, t.done_by = "done", datetime.utcnow(), user.id if user else None
            if note:
                t.note = note[:1000]
            finished = _maybe_finish(db, t.journey)
            db.commit()
            if finished:
                _emit(db, "journey.completed", t.journey)
            return t
        from app.models.shopfloor import PPEIssue
        ids = []
        for item in (t.config or {}).get("items") or []:
            name = str(item.get("item") or "").strip()[:60]
            if not name:
                continue
            row = PPEIssue(employee_id=person.id, item=name, size=(str(sizes.get(name) or item.get("size") or "")[:20] or None),
                           quantity=int(item.get("quantity") or 1), issued_on=date.today(),
                           notes=f"Journey: {t.journey.template_name}"[:200], issued_by=user.id if user else None)
            db.add(row)
            db.flush()
            ids.append(row.id)
        evidence["ppe_issue_ids"] = ids
    elif t.type == "issue_asset" and values.get("asset_id"):
        # Phase 14 C: a real asset from the register, handed to the person (they acknowledge it in the app)
        from app.models.asset import Asset
        from app.services import assets
        a = db.get(Asset, int(values["asset_id"]))
        if a is None:
            raise HTTPException(422, [{"loc": ["body", "values", "asset_id"], "msg": "Not an asset in the register",
                                       "type": "value_error"}])
        if user is None:
            raise HTTPException(403, "Sign in to hand over an asset")
        if person is None:                              # kept for the joiner, handed over on Day 1
            assets.reserve_check(db, user, a, t.id)
            evidence["issue_on_day_1"] = True
        else:
            assets.assign(db, user, a, person.id, note=f"Journey: {t.journey.template_name}"[:300], step=True)
        evidence["asset_id"], evidence["asset_tag"] = a.id, a.tag
    elif t.type == "issue_asset":
        tag = str(values.get("asset_tag") or "").strip()
        if not tag:
            raise HTTPException(422, [{"loc": ["body", "values", "asset_tag"], "msg": "The asset tag or serial number",
                                       "type": "missing"}])
        evidence["asset_tag"] = tag[:60]
    elif t.type == "letter":
        if values.get("document_id"):
            evidence["document_id"] = int(values["document_id"])
    elif t.type == "meeting":                                   # Phase 5: the host or HR marks it
        if not isinstance(values.get("attended"), bool):
            raise HTTPException(422, [{"loc": ["body", "values", "attended"], "msg": "Attended or not attended",
                                       "type": "missing"}])
        evidence["attended"] = values["attended"]
    elif t.type in AUTO_TYPES:
        evidence.update(_run_auto(db, t))
    if values.get("charge") not in (None, "", 0, "0"):   # Phase 13: e.g. a laptop not returned
        try:
            amount = round(float(values["charge"]), 2)
        except (TypeError, ValueError):
            raise HTTPException(422, [{"loc": ["body", "values", "charge"], "msg": "An amount, e.g. 1500", "type": "value_error"}])
        if amount < 0 or amount > 10_000_000:
            raise HTTPException(422, [{"loc": ["body", "values", "charge"], "msg": "0 to 10,000,000", "type": "value_error"}])
        if amount:
            evidence["charge"] = {"amount": amount, "label": str(values.get("charge_label") or t.title)[:120]}
    t.evidence = evidence or None
    t.status, t.done_at, t.done_by = "done", datetime.utcnow(), user.id if user else None
    if note:
        t.note = note[:1000]
    finished = _maybe_finish(db, t.journey)
    db.commit()
    if finished:
        _emit(db, "journey.completed", t.journey)
    return t


def skip(db: Session, t: JourneyTask, user: Employee, note: str) -> JourneyTask:
    _ensure(db, user, t)
    if not (note or "").strip():
        raise HTTPException(422, [{"loc": ["body", "note"], "msg": "Say why it is skipped", "type": "missing"}])
    if t.required and user.role != "admin":
        raise HTTPException(403, "Only HR can skip a required step")
    t.status, t.done_at, t.done_by, t.note = "skipped", datetime.utcnow(), user.id, note.strip()[:1000]
    finished = _maybe_finish(db, t.journey)
    db.commit()
    if finished:
        _emit(db, "journey.completed", t.journey)
    return t


def reopen(db: Session, t: JourneyTask) -> JourneyTask:
    if t.status == "open":
        raise HTTPException(409, "This task is already open")
    t.status, t.done_at, t.done_by, t.reminded = "open", None, None, 0
    if t.journey.status == "completed":
        t.journey.status, t.journey.completed_at = "active", None
    db.commit()
    return t


def _emit(db: Session, event: str, j: Journey, extra: dict | None = None) -> None:
    from app.services import webhooks
    p = j.employee
    try:
        webhooks.emit(db, event, {"journey_id": j.id, "kind": j.kind, "template": j.template_name,
                                  "employee_id": p.id if p else None, "employee_code": p.employee_code if p else None,
                                  "candidate_id": j.candidate_id, "name": j.subject_name,
                                  "anchor_date": j.anchor_date.isoformat(),
                                  **(extra or {})})
    except Exception:  # noqa: BLE001  (an event problem never breaks the task)
        log.exception("journey event %s", event)


def _run_auto(db: Session, t: JourneyTask) -> dict:
    """Webhook / WhatsApp steps: what happened, for the evidence."""
    p = t.journey.employee
    if t.type == "assign_course":                                   # 34 J: the joiner gets a course
        if p is None:
            raise HTTPException(409, "The course is assigned once the joiner has joined")
        from app.services import learning
        a = learning.assign_from_journey(db, p, (t.config or {}).get("course_id"), (t.config or {}).get("due_days", 7))
        return {"auto": f"course assigned (#{a.id})" if a else "course not assigned (switched off or removed)",
                **({"assignment_id": a.id} if a else {})}
    if t.type == "webhook":
        _emit(db, "journey.step", t.journey, {"task_id": t.id, "step": t.title, "owner": t.owner})
        return {"auto": "webhook sent (journey.step)"}
    from app.services import messaging
    msg = str((t.config or {}).get("message") or t.title)
    if p is None and t.journey.candidate is not None:                # before Day 1: to the joiner's phone
        c = t.journey.candidate
        from app.services import candidates
        ent = candidates.entity_of(db, c)
        sent = messaging.notify_phone(db, c.phone, ent.country if ent else None, "hr_message", lang=c.language,
                                      candidate_id=c.id, name=c.name.split(" ")[0], message=msg)
        return {"auto": f"WhatsApp {'queued' if sent else 'not sent (messaging off)'}"}
    sent = messaging.notify_employee(db, p, "hr_message", message=msg) if p else None
    return {"auto": f"WhatsApp {'queued' if sent else 'not sent (no opt-in, or messaging off)'}"}


# ─────────────────────────────────────────────────────────────── the daily job

def run_daily(db: Session, today: date | None = None) -> dict:
    from app.services.notification_service import notify
    today = today or date.today()
    out = {"auto": 0, "reminders": 0, "escalations": 0}
    from app.services import helpdesk, journey_links           # Phase 5: vendors' links by e-mail, joiners' IT tickets
    links, tickets = journey_links.send_new(db), helpdesk.open_joiner_tickets(db)
    out.update({k: v for k, v in (("vendor_links", links), ("joiner_tickets", tickets)) if v})
    rows = (db.query(JourneyTask).join(Journey).filter(Journey.status == "active", JourneyTask.status == "open",
                                                       JourneyTask.due_date <= today).all())
    cache: dict = {}
    for t in rows:
        try:
            if t.type in AUTO_TYPES:
                if t.type == "assign_course" and t.journey.employee is None:
                    continue                                        # before Day 1: waits for the joiner
                complete(db, t, None)
                out["auto"] += 1
                continue
            who = t.journey.subject_name or "a joiner"
            link = f"/journeys/{t.journey_id}"
            if t.due_date == today and t.reminded < 1:
                for pid in ([t.assignee_id] if t.assignee_id else hr_for(db, t.journey.employee, cache)):
                    notify(db, pid, title="Task due today", message=f"{t.title} for {who}.", category="task",
                           link=link, commit=False)
                if t.owner == "vendor":
                    journey_links.remind(db, t)                 # Phase 5: the vendor's link again
                t.reminded = 1
                out["reminders"] += 1
            elif t.due_date < today and t.reminded < 2:
                targets = set(hr_for(db, t.journey.employee, cache))
                if t.assignee_id:
                    targets.add(t.assignee_id)
                    a = db.get(Employee, t.assignee_id)
                    if a and a.reporting_manager_id:
                        targets.add(a.reporting_manager_id)
                days = (today - t.due_date).days
                for pid in targets:
                    notify(db, pid, title="Overdue task", category="task", link=link, commit=False,
                           message=f"{t.title} for {who} is {days} day{'s' if days != 1 else ''} late"
                                   + (f" ({t.assignee.name})" if t.assignee else " (no one is assigned)") + ".")
                t.reminded = 2
                out["escalations"] += 1
            db.commit()
        except Exception:  # noqa: BLE001  (one bad task never stops the rest)
            db.rollback()
            log.exception("journey task %s", t.id)
    return out


# ─────────────────────────────────────────────────────────────── views

def task_view(t: JourneyTask, today: date | None = None) -> dict:
    today = today or date.today()
    j = t.journey
    return {"id": t.id, "journey_id": t.journey_id, "title": t.title, "owner": t.owner, "type": t.type,
            "required": t.required, "help": t.help, "config": t.config or {}, "offset_days": t.offset_days,
            "due_date": t.due_date.isoformat(), "status": t.status, "note": t.note, "evidence": t.evidence,
            "assignee": {"id": t.assignee_id, "name": t.assignee.name} if t.assignee else None,
            "done_at": t.done_at.isoformat() if t.done_at else None,
            "overdue": t.status == "open" and t.due_date < today,
            "person": {"id": j.employee_id, "name": j.subject_name, "candidate_id": j.candidate_id},
            "journey": {"kind": j.kind, "template": j.template_name, "status": j.status}}


def own_steps(tasks) -> list:
    """Phase 5: what the person sees of their own journey: their steps and their meetings, no internal ones."""
    return [t for t in tasks if t.owner in ("employee", "candidate") or t.type == "meeting"]


def journey_view(j: Journey, with_tasks: bool = True, own: bool = False) -> dict:
    tasks = own_steps(j.tasks) if own else list(j.tasks)
    required = [t for t in tasks if t.required]
    done = [t for t in required if t.status in ("done", "skipped")]
    today = date.today()
    out = {"id": j.id, "kind": j.kind, "template_id": j.template_id, "template": j.template_name,
           "employee": {"id": j.employee_id, "name": j.subject_name,
                        "employee_code": j.employee.employee_code if j.employee else None},
           "candidate_id": j.candidate_id,
           "buddy": {"id": j.buddy_id, "name": j.buddy.name} if j.buddy else None,
           "anchor_date": j.anchor_date.isoformat(), "status": j.status, "note": j.note,
           "progress": round(100 * len(done) / len(required)) if required else 100,
           "open": sum(1 for t in tasks if t.status == "open"),
           "overdue": sum(1 for t in tasks if t.status == "open" and t.due_date < today),
           "created_at": j.created_at.isoformat() if j.created_at else None,
           "completed_at": j.completed_at.isoformat() if j.completed_at else None}
    if with_tasks:
        out["tasks"] = [task_view(t, today) for t in tasks]
    return out


def template_view(t: JourneyTemplate) -> dict:
    return {"id": t.id, "kind": t.kind, "name": t.name, "description": t.description, "conditions": t.conditions or {},
            "is_active": t.is_active, "steps": [step_view(s) for s in t.steps], "documents": t.documents or [],
            "version": t.updated_at.isoformat() if t.updated_at else None}


def step_view(s: JourneyStep) -> dict:
    return {"id": s.id, "sort": s.sort, "title": s.title, "owner": s.owner, "offset_days": s.offset_days,
            "required": s.required, "type": s.type, "help": s.help, "config": s.config or {}}


__all__ = ["KINDS", "OWNERS", "STEP_TYPES", "seed_defaults", "pick_template", "start", "complete", "skip", "reopen",
           "run_daily", "journey_view", "task_view", "template_view"]
