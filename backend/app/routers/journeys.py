"""
Phase 11 A: journeys (onboarding and, later, pre-boarding, probation and exit).

  GET  /journeys/meta                            kinds, owners, step types, conditions (for the editor)
  GET/POST /journeys/templates, GET/PUT/DELETE /journeys/templates/{id}, POST .../copy, GET .../preview (HR)
  GET/PUT /journeys/owners                       who does IT / Admin / Stores / Finance steps, per site (HR)
  GET  /journeys/tasks/mine                      my open tasks (HR: also the shared HR queue)
  POST /journeys/tasks/{id}/done|skip|reopen|reassign, POST/GET /journeys/tasks/{id}/file
  POST /journeys/run                             the daily job now (HR)
  GET/POST /journeys, GET/PUT /journeys/{id}, POST /journeys/{id}/cancel
"""
import os
import re
import uuid
from datetime import date, datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, is_manager_of, require_admin
from app.core.versioning import check_version
from app.models.employee import Employee
from app.models.journey import (KINDS, OWNERS, ROLE_OWNERS, STEP_TYPES, Journey, JourneyOwner, JourneyStep,
                                JourneyTask, JourneyTemplate)
from app.services import journeys as svc
from app.services.audit_service import log_action
from app.services import filestore                    # 28 O: files decrypted when sent

router = APIRouter(prefix="/journeys", tags=["Journeys"])

FILES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "journeys")
MAX_FILE = 10 * 1024 * 1024
FILE_TYPES = {".pdf": b"%PDF", ".png": b"\x89PNG", ".jpg": b"\xff\xd8", ".jpeg": b"\xff\xd8", ".webp": b"RIFF"}
LETTERS = ("offer_letter", "appointment_letter", "promotion_letter", "appraisal_letter", "relieving_letter",
           "warning_letter")
LABELS = {
    "kinds": {"preboarding": "Pre-boarding", "onboarding": "Onboarding", "probation": "Probation",
              "confirmation": "Confirmation", "exit": "Exit"},
    "owners": {"hr": "HR", "it": "IT", "admin": "Admin", "stores": "Stores", "finance": "Finance",
               "manager": "Their manager", "buddy": "Their buddy", "employee": "The employee",
               "candidate": "The candidate", "security": "Security", "facilities": "Facilities", "payroll": "Payroll",
               "vendor": "Outside vendor"},
    "types": {"checklist": "Tick when done", "form": "Fill a form", "upload": "Upload a file",
              "acknowledge": "Read and accept", "issue_ppe": "Issue PPE", "issue_asset": "Issue an asset",
              "letter": "A letter", "webhook": "Tell the company's IT (webhook)",
              "whatsapp": "Send a WhatsApp message", "assign_course": "Assign a course",
              "helpdesk": "HelpDesk ticket (IT access and devices)", "meeting": "Orientation meeting"},
    "conditions": {"entity_id": "Company", "location_id": "Site", "department": "Department",
                   "employment_type": "Employment type", "pay_basis": "Pay basis", "country": "Country", "site_type": "Kind of site",
                   "grade_id": "Grade"},
}


# ─────────────────────────────────────────────────────────────── schemas

class StepIn(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    owner: Literal[OWNERS] = "hr"
    offset_days: int = Field(0, ge=-365, le=365)
    required: bool = True
    type: Literal[STEP_TYPES] = "checklist"
    help: Optional[str] = Field(None, max_length=500)
    config: dict = {}

    @model_validator(mode="after")
    def by_type(self):
        c = self.config or {}
        from app.models.exit import KINDS as EXIT_KINDS
        kinds = [k for k in (c.get("exit_kinds") or []) if k in EXIT_KINDS]      # 69: an exit step for some kinds
        grades = _ints(c.get("grade_ids"), "Only for grades")                    # Phase 5: a step for some grades
        floor = c.get("min_level")                                               # §80: a grade level and above
        if floor in ("", None):
            floor = None
        elif isinstance(floor, bool) or not isinstance(floor, int) or not 0 <= floor <= 99:
            raise ValueError("Grade level and above: a level from 0 to 99")
        contact = _contact(c.get("contact")) if self.owner == "vendor" else None
        if self.owner == "vendor" and self.type != "checklist":
            raise ValueError("An outside vendor's step is a tick-box step (they mark it done from a link)")
        if self.type == "issue_ppe":
            items = [i for i in (c.get("items") or []) if isinstance(i, dict) and str(i.get("item") or "").strip()]
            if not items:
                raise ValueError("Issue PPE: list at least one item")
            if len(items) > 30:
                raise ValueError("Issue PPE: at most 30 items")
            self.config = {"items": [{"item": str(i["item"]).strip()[:60],
                                      **({"size": str(i["size"])[:20]} if i.get("size") else {}),
                                      "quantity": max(1, min(int(i.get("quantity") or 1), 99))} for i in items]}
        elif self.type == "whatsapp":
            msg = str(c.get("message") or "").strip()
            if len(msg) < 2 or len(msg) > 500:
                raise ValueError("WhatsApp: write the message (2 to 500 characters)")
            if self.owner not in ("hr", "manager"):
                self.owner = "hr"
            self.config = {"message": msg}
        elif self.type == "assign_course":
            try:
                cid, days = int(c.get("course_id") or 0), int(c.get("due_days") if c.get("due_days") not in (None, "") else 7)
            except (TypeError, ValueError):
                raise ValueError("Assign a course: pick the course") from None
            if cid <= 0:
                raise ValueError("Assign a course: pick the course")
            if not 0 <= days <= 365:
                raise ValueError("Assign a course: due within 0 to 365 days")
            self.config = {"course_id": cid, "due_days": days}
        elif self.type == "acknowledge":
            self.config = {"text": str(c.get("text") or "I have read and accept this.").strip()[:1000],
                           **({"url": str(c["url"])[:300]} if c.get("url") else {})}
        elif self.type == "form":
            fields = [str(f) for f in (c.get("fields") or []) if str(f).strip()]
            if not fields:
                raise ValueError("Form: pick at least one custom field")
            self.config = {"fields": fields[:30]}
        elif self.type == "letter":
            if c.get("document_type") not in LETTERS:
                raise ValueError(f"Letter: one of {', '.join(LETTERS)}")
            self.config = {"document_type": c["document_type"]}
        elif self.type == "helpdesk":                                         # Phase 5: an IT ticket for the joiner
            words = lambda k: [str(x).strip()[:60] for x in (c.get(k) or []) if str(x).strip()][:20]  # noqa: E731
            self.config = {**({"category_id": _ints([c["category_id"]], "Category")[0]} if c.get("category_id") else {}),
                           "systems": words("systems"), "devices": words("devices"),
                           **({"note": str(c["note"]).strip()[:500]} if str(c.get("note") or "").strip() else {})}
        elif self.type == "meeting":                                          # Phase 5: an orientation meeting
            when = str(c.get("time") or "").strip()
            if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", when):
                raise ValueError("Meeting: a time, e.g. 10:30")
            try:
                minutes = int(c.get("minutes") or 30)
            except (TypeError, ValueError):
                raise ValueError("Meeting: minutes, 15 to 480") from None
            if not 15 <= minutes <= 480:
                raise ValueError("Meeting: minutes, 15 to 480")
            place = str(c.get("place") or "").strip()
            if len(place) < 2 or len(place) > 160:
                raise ValueError("Meeting: where (2 to 160 characters)")
            if self.owner in ("candidate", "vendor"):
                raise ValueError("Meeting: the host is someone in the company")
            self.config = {"time": when, "minutes": minutes, "place": place,
                           **({"host_id": _ints([c["host_id"]], "Host")[0]} if c.get("host_id") else {})}
        else:
            self.config = {}
        if kinds:
            self.config = {**self.config, "exit_kinds": list(dict.fromkeys(kinds))}
        if grades:
            self.config = {**self.config, "grade_ids": grades}
        if floor is not None:
            self.config = {**self.config, "min_level": floor}
        if contact:
            self.config = {**self.config, "contact": contact}
        return self


def _ints(v, what: str) -> list[int]:
    try:
        return sorted({int(x) for x in (v or [])})
    except (TypeError, ValueError):
        raise ValueError(f"{what}: pick from the list") from None


def _contact(c) -> dict | None:
    """An outside vendor's contact on the step (else the site's, under Owners)."""
    if not c:
        return None
    email = str((c or {}).get("email") or "").strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 120:
        raise ValueError("Outside vendor: an e-mail address")
    return {"name": str(c.get("name") or "").strip()[:120], "email": email}


CONDITION_KEYS = svc.CONDITION_KEYS


def _clean_conditions(v: dict) -> dict:
    bad = [k for k in v if k not in CONDITION_KEYS]
    if bad:
        raise ValueError(f"Unknown condition {', '.join(bad)}")
    return {k: x for k, x in v.items() if x not in (None, "", [])}


class TemplateIn(BaseModel):
    kind: Literal[KINDS] = "onboarding"
    name: str = Field(..., min_length=2, max_length=120)
    description: Optional[str] = Field(None, max_length=500)
    conditions: dict = {}
    is_active: bool = True
    steps: list[StepIn] = Field(..., min_length=1, max_length=60)
    documents: list[dict] = Field(default_factory=list, max_length=40)     # Phase 5: the joiner's document set

    @field_validator("conditions")
    @classmethod
    def known(cls, v):
        return _clean_conditions(v)


class TemplateUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=120)
    description: Optional[str] = Field(None, max_length=500)
    conditions: Optional[dict] = None
    is_active: Optional[bool] = None
    steps: Optional[list[StepIn]] = Field(None, min_length=1, max_length=60)
    documents: Optional[list[dict]] = Field(None, max_length=40)

    @field_validator("conditions")
    @classmethod
    def known(cls, v):
        return v if v is None else _clean_conditions(v)


class OwnerIn(BaseModel):
    owner: Literal[ROLE_OWNERS]
    location_id: Optional[int] = None
    person_id: Optional[int] = None
    contact_name: Optional[str] = Field(None, max_length=120)           # Phase 5: an outside vendor
    contact_email: Optional[str] = Field(None, max_length=120)

    @model_validator(mode="after")
    def who(self):
        if self.owner == "vendor":
            c = _contact({"name": self.contact_name, "email": self.contact_email}) if self.contact_email else None
            if c is None:
                raise ValueError("Outside vendor: an e-mail address")
            self.contact_name, self.contact_email, self.person_id = c["name"] or None, c["email"], None
        elif self.person_id is None:
            raise ValueError("Pick the person")
        return self


def _anchor(v: date | None) -> date | None:
    from datetime import timedelta
    if v is not None and not (date.today() - timedelta(days=730) <= v <= date.today() + timedelta(days=365)):
        raise ValueError("A date within 2 years back and 1 year ahead")
    return v


class JourneyIn(BaseModel):
    employee_id: int
    kind: Literal[KINDS] = "onboarding"
    template_id: Optional[int] = None
    anchor_date: date
    buddy_id: Optional[int] = None
    note: Optional[str] = Field(None, max_length=300)

    @field_validator("anchor_date")
    @classmethod
    def check_anchor(cls, v):
        return _anchor(v)


class JourneyUpdate(BaseModel):
    anchor_date: Optional[date] = None
    buddy_id: Optional[int] = None
    note: Optional[str] = Field(None, max_length=300)

    @field_validator("anchor_date")
    @classmethod
    def check_anchor(cls, v):
        return _anchor(v)


class DoneIn(BaseModel):
    note: Optional[str] = Field(None, max_length=1000)
    values: dict = {}


class NoteIn(BaseModel):
    note: str = Field("", max_length=1000)


class ReassignIn(BaseModel):
    assignee_id: int


class MoveIn(BaseModel):
    due_date: date


# ─────────────────────────────────────────────────────────────── helpers

def _check_set(db: Session, kind: str, steps: list[StepIn] | None, documents: list | None) -> list | None:
    """Phase 5: grades and HelpDesk categories that exist, HelpDesk steps only in onboarding, a valid document set."""
    from app.models.helpdesk import HelpCategory
    from app.models.job import PayGrade
    from app.services import joiner_documents
    errors = []
    for i, s in enumerate(steps or []):
        c = s.config or {}
        if c.get("grade_ids") and db.query(PayGrade).filter(PayGrade.id.in_(c["grade_ids"])).count() != len(c["grade_ids"]):
            errors.append({"loc": ["body", "steps", i, "config", "grade_ids"], "msg": "Pick grades from the list",
                           "type": "value_error"})
        if s.type == "helpdesk" and kind not in ("preboarding", "onboarding"):
            errors.append({"loc": ["body", "steps", i, "type"], "msg": "A HelpDesk ticket step is for joiners (onboarding)",
                           "type": "value_error"})
        if c.get("category_id") and db.get(HelpCategory, c["category_id"]) is None:
            errors.append({"loc": ["body", "steps", i, "config", "category_id"], "msg": "Pick a helpdesk category",
                           "type": "value_error"})
        if c.get("host_id") and db.get(Employee, c["host_id"]) is None:
            errors.append({"loc": ["body", "steps", i, "config", "host_id"], "msg": "Pick the host", "type": "value_error"})
    if errors:
        raise HTTPException(422, errors)
    if documents is None:
        return None
    if documents and kind != "onboarding":
        raise HTTPException(422, [{"loc": ["body", "documents"], "msg": "A document set is for onboarding templates",
                                   "type": "value_error"}])
    items = joiner_documents.clean_items(documents)
    joiner_documents.check_forms(db, items)
    return items


def _check_fields(db: Session, steps: list[StepIn]) -> None:
    from app.services import custom_fields
    keys = {f.key for f in custom_fields.definitions(db, "employee", active_only=True)}
    errors = []
    for i, s in enumerate(steps):
        if s.type == "form":
            for f in s.config.get("fields", []):
                if f not in keys:
                    errors.append({"loc": ["body", "steps", i, "config", "fields"],
                                   "msg": f"No active custom field '{f}' (Organisation -> Custom fields)", "type": "value_error"})
    if errors:
        raise HTTPException(422, errors)


def _template(db: Session, template_id: int) -> JourneyTemplate:
    t = db.get(JourneyTemplate, template_id)
    if t is None:
        raise HTTPException(404, "Template not found")
    return t


def _journey(db: Session, journey_id: int) -> Journey:
    j = db.get(Journey, journey_id)
    if j is None:
        raise HTTPException(404, "Journey not found")
    return j


def _task(db: Session, task_id: int) -> JourneyTask:
    t = db.get(JourneyTask, task_id)
    if t is None or t.journey is None:
        raise HTTPException(404, "Task not found")
    return t


def _may_see(db: Session, user: Employee, j: Journey) -> bool:
    if user.role == "admin":
        return True
    from app.services import exits
    if j.id in exits.hidden_journey_ids(db):                   # 69: a confidential exit: its task owners only
        return any(t.assignee_id == user.id for t in j.tasks)
    if j.employee_id == user.id:
        return True
    if j.candidate is not None and j.candidate.reporting_manager_id == user.id:
        return True
    if j.employee_id and is_manager_of(user, j.employee_id, db):
        return True
    return any(t.assignee_id == user.id for t in j.tasks) or j.buddy_id == user.id


def _sees_evidence(db: Session, user: Employee, t: JourneyTask) -> bool:
    """A task's evidence (its file): HR, the task's own assignee, or an owner of that task's role for the person's
    site or everywhere (Phase 5: not every journey owner)."""
    if user.role == "admin" or t.assignee_id == user.id:
        return True
    loc = getattr(t.journey.employee or t.journey.candidate, "location_id", None)
    return db.query(JourneyOwner.id).filter(JourneyOwner.person_id == user.id, JourneyOwner.owner == t.owner,
                                            or_(JourneyOwner.location_id.is_(None),
                                                JourneyOwner.location_id == loc)).first() is not None


def _person(db: Session, person_id: Optional[int], what: str) -> Optional[Employee]:
    if person_id is None:
        return None
    p = db.get(Employee, person_id)
    if p is None or not p.is_active:
        raise HTTPException(404, f"The {what} was not found")
    return p


# ─────────────────────────────────────────────────────────────── meta & templates

@router.get("/meta")
def meta(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    out = {"kinds": list(KINDS), "owners": list(OWNERS), "role_owners": list(ROLE_OWNERS), "types": list(STEP_TYPES),
           "conditions": list(CONDITION_KEYS), "letters": list(LETTERS), "labels": LABELS}
    if current_user.role == "admin":                         # Phase 5: grade names for rules (no pay bands)
        from app.models.job import PayGrade
        out["grades"] = [{"id": g.id, "name": g.name, "level": g.level}                    # §80: the level too
                         for g in db.query(PayGrade).filter(PayGrade.is_active == True)  # noqa: E712
                         .order_by(PayGrade.name)]
    return out


@router.get("/templates")
def list_templates(kind: Optional[str] = None, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    svc.seed_defaults(db)
    from app.services import exits
    exits.seed_exit_template(db)                             # 48 B6: HR can edit them before the first exit
    db.commit()
    q = db.query(JourneyTemplate)
    if kind:
        q = q.filter(JourneyTemplate.kind == kind)
    from collections import Counter
    used = Counter(tid for (tid,) in db.query(Journey.template_id).filter(Journey.status == "active"))
    return [{**svc.template_view(t), "active_journeys": used.get(t.id, 0)}
            for t in q.order_by(JourneyTemplate.kind, JourneyTemplate.name)]


@router.post("/templates", status_code=201)
def add_template(payload: TemplateIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    _check_fields(db, payload.steps)
    items = _check_set(db, payload.kind, payload.steps, payload.documents)
    t = JourneyTemplate(kind=payload.kind, name=payload.name.strip(), description=payload.description,
                        conditions=payload.conditions, is_active=payload.is_active, created_by=current_user.id,
                        documents=items or [])
    t.steps = [JourneyStep(sort=(i + 1) * 10, **s.model_dump()) for i, s in enumerate(payload.steps)]
    db.add(t)
    db.commit()
    db.refresh(t)
    log_action(db, "journey_template_added", current_user.id, {"name": t.name, "steps": len(t.steps)}, request=request,
               resource_type="journey_template", resource_id=t.id)
    return svc.template_view(t)


@router.get("/templates/{template_id}")
def get_template(template_id: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return svc.template_view(_template(db, template_id))


@router.put("/templates/{template_id}")
def update_template(template_id: int, payload: TemplateUpdate, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_admin), if_match: Optional[str] = Header(None, alias="If-Match")):
    t = _template(db, template_id)
    check_version(t, if_match, f"The template {t.name}")
    if payload.name is not None:
        t.name = payload.name.strip()
    if payload.description is not None:
        t.description = payload.description or None
    if payload.conditions is not None:
        t.conditions = payload.conditions
    if payload.is_active is not None:
        t.is_active = payload.is_active
    if payload.steps is not None or payload.documents is not None:
        items = _check_set(db, t.kind, payload.steps, payload.documents)
        if items is not None:
            t.documents = items
    if payload.steps is not None:
        _check_fields(db, payload.steps)
        # Running journeys keep their own copy of the steps; only new journeys see the change
        t.steps = [JourneyStep(sort=(i + 1) * 10, **s.model_dump()) for i, s in enumerate(payload.steps)]
    t.updated_at = datetime.utcnow()                     # a steps-only change is a new version too
    db.commit()
    db.refresh(t)
    log_action(db, "journey_template_updated", current_user.id, {"name": t.name, "steps": len(t.steps)},
               request=request, resource_type="journey_template", resource_id=t.id)
    return svc.template_view(t)


@router.post("/templates/{template_id}/copy", status_code=201)
def copy_template(template_id: int, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_admin)):
    src = _template(db, template_id)
    t = JourneyTemplate(kind=src.kind, name=f"{src.name} (copy)"[:120], description=src.description,
                        conditions=dict(src.conditions or {}), is_active=False, created_by=current_user.id,
                        documents=list(src.documents or []))
    t.steps = [JourneyStep(sort=s.sort, title=s.title, owner=s.owner, offset_days=s.offset_days, required=s.required,
                           type=s.type, help=s.help, config=dict(s.config or {})) for s in src.steps]
    db.add(t)
    db.commit()
    db.refresh(t)
    log_action(db, "journey_template_copied", current_user.id, {"from": src.name}, request=request,
               resource_type="journey_template", resource_id=t.id)
    return svc.template_view(t)


@router.delete("/templates/{template_id}", status_code=204)
def delete_template(template_id: int, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_admin)):
    t = _template(db, template_id)
    if db.query(Journey.id).filter(Journey.template_id == t.id).first():
        raise HTTPException(409, "Journeys were started from this template; switch it off instead")
    name = t.name
    db.delete(t)
    db.commit()
    log_action(db, "journey_template_deleted", current_user.id, {"name": name}, request=request,
               resource_type="journey_template", resource_id=template_id)
    from fastapi import Response
    return Response(status_code=204)


@router.get("/templates/{template_id}/preview")
def preview(template_id: int, employee_id: int, anchor_date: Optional[date] = None, db: Session = Depends(get_db),
            _: Employee = Depends(require_admin)):
    """What a journey from this template would look like for one person: dates and who."""
    t = _template(db, template_id)
    p = _person(db, employee_id, "employee")
    anchor = anchor_date or date.today()
    from datetime import timedelta
    from types import SimpleNamespace
    fake = SimpleNamespace(buddy_id=None)                     # resolve() only needs the buddy
    rows = []
    for s in t.steps:
        who = svc.resolve(db, s.owner, p, fake)
        person = db.get(Employee, who) if who else None
        rows.append({**svc.step_view(s), "due_date": (anchor + timedelta(days=s.offset_days)).isoformat(),
                     "assignee": {"id": person.id, "name": person.name} if person else None,
                     "applies": svc.fits_step(s, None, p.grade_id, svc.grade_level(db, p.grade_id))})   # Phase 5, §80
    return {"template": t.name, "fits": svc.fits(t.conditions, svc.facts(db, p)), "steps": rows}


# ─────────────────────────────────────────────────────────────── owners

def _owner_rows(db: Session):
    """An HR Head limited to some companies sees and sets only their sites' owners (Group HR: all)."""
    from app.services import org_scope
    q = db.query(JourneyOwner)
    scope = org_scope.current(db)
    if scope is not None:
        q = q.filter(JourneyOwner.location_id.in_(scope.location_ids or [-1]))
    return q, scope


@router.get("/owners")
def get_owners(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    q, _scope = _owner_rows(db)
    return [{"id": o.id, "owner": o.owner, "location_id": o.location_id,
             "person": {"id": o.person_id, "name": o.person.name if o.person else None} if o.person_id else None,
             "contact": {"name": o.contact_name, "email": o.contact_email} if o.contact_email else None}
            for o in q.order_by(JourneyOwner.owner, JourneyOwner.location_id)]


@router.put("/owners")
def put_owners(payload: list[OwnerIn], request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_admin)):
    seen = set()
    for o in payload:
        if (o.owner, o.location_id) in seen:
            raise HTTPException(400, f"{LABELS['owners'][o.owner]} is listed twice for the same site")
        seen.add((o.owner, o.location_id))
        if o.person_id is not None:
            _person(db, o.person_id, "person")
    q, scope = _owner_rows(db)
    if scope is not None and any(o.location_id not in scope.location_ids for o in payload):
        raise HTTPException(403, "Group HR sets the owners for every site and for sites outside the ones you manage")
    q.delete(synchronize_session=False)
    for o in payload:
        db.add(JourneyOwner(owner=o.owner, location_id=o.location_id, person_id=o.person_id,
                            contact_name=o.contact_name, contact_email=o.contact_email))
    db.flush()                                    # the session does not autoflush
    # open tasks follow the new owners
    for j in db.query(Journey).filter(Journey.status == "active"):
        svc.reassign_owners(db, j)
    db.commit()
    log_action(db, "journey_owners_changed", current_user.id, {"owners": [o.model_dump() for o in payload]},
               request=request, resource_type="settings")
    return get_owners(db)


# ─────────────────────────────────────────────────────────────── tasks

@router.get("/tasks/mine")
def my_tasks(status: str = "open", db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    q = db.query(JourneyTask).join(Journey).filter(Journey.status == "active")
    if status != "all":
        q = q.filter(JourneyTask.status == status)
    if current_user.role == "admin":
        q = q.filter(or_(JourneyTask.assignee_id == current_user.id, JourneyTask.assignee_id.is_(None)))
    else:
        q = q.filter(JourneyTask.assignee_id == current_user.id)
    return [svc.task_view(t) for t in q.order_by(JourneyTask.due_date, JourneyTask.sort).limit(500)]


@router.post("/tasks/{task_id}/done")
def task_done(task_id: int, payload: DoneIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    t = svc.complete(db, _task(db, task_id), current_user, payload.note, payload.values)
    log_action(db, "journey_task_done", current_user.id, {"task": t.title, "journey": t.journey_id}, request=request,
               resource_type="journey_task", resource_id=t.id)
    return svc.task_view(t)


@router.post("/tasks/{task_id}/skip")
def task_skip(task_id: int, payload: NoteIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    t = svc.skip(db, _task(db, task_id), current_user, payload.note)
    log_action(db, "journey_task_skipped", current_user.id, {"task": t.title, "note": t.note}, request=request,
               resource_type="journey_task", resource_id=t.id)
    return svc.task_view(t)


@router.post("/tasks/{task_id}/reopen")
def task_reopen(task_id: int, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_admin)):
    t = _task(db, task_id)
    if t.journey.status == "cancelled":
        raise HTTPException(409, "This journey was cancelled")
    t = svc.reopen(db, t)
    log_action(db, "journey_task_reopened", current_user.id, {"task": t.title}, request=request,
               resource_type="journey_task", resource_id=t.id)
    return svc.task_view(t)


@router.post("/tasks/{task_id}/reassign")
def task_reassign(task_id: int, payload: ReassignIn, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_admin)):
    t = _task(db, task_id)
    if t.status != "open":
        raise HTTPException(409, f"This task is already {t.status}")
    p = _person(db, payload.assignee_id, "person")
    t.assignee_id, t.reminded = p.id, 0
    db.commit()
    from app.services.notification_service import notify
    notify(db, p.id, title="A task for you", message=f"{t.title} for {t.journey.employee.name if t.journey.employee else 'a joiner'}"
           f", due {t.due_date:%d %b}.", category="task", link=f"/journeys/{t.journey_id}", created_by=current_user.id)
    log_action(db, "journey_task_reassigned", current_user.id, {"task": t.title, "to": p.name}, request=request,
               resource_type="journey_task", resource_id=t.id)
    return svc.task_view(t)


@router.post("/tasks/{task_id}/move")
def task_move(task_id: int, payload: MoveIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    """Phase 5: a meeting to another day (the host or HR)."""
    t = svc.move(db, _task(db, task_id), current_user, payload.due_date)
    log_action(db, "journey_meeting_moved", current_user.id, {"task": t.title, "to": payload.due_date.isoformat()},
               request=request, resource_type="journey_task", resource_id=t.id)
    return svc.task_view(t)


@router.post("/tasks/{task_id}/vendor-link")
def task_vendor_link(task_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    """Phase 5: the outside vendor's link again (the earlier one stops)."""
    from app.services import exits, journey_links
    t = _task(db, task_id)
    if t.owner != "vendor" or t.status != "open":
        raise HTTPException(409, "Not an open step of an outside vendor")
    if t.journey_id in exits.hidden_journey_ids(db):
        raise HTTPException(409, "This exit is confidential until it is released")
    return {"sent": journey_links.send(db, t, by=current_user.id)}


@router.post("/tasks/{task_id}/file")
async def task_file(task_id: int, request: Request, file: UploadFile = File(...), db: Session = Depends(get_db),
                    current_user: Employee = Depends(get_current_user)):
    t = _task(db, task_id)
    svc._ensure(db, current_user, t)
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in FILE_TYPES:
        raise HTTPException(415, "A PDF, JPG, PNG or WebP file, please")
    data = await file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise HTTPException(413, "The file is over 10 MB")
    if not data.startswith(FILE_TYPES[ext]):
        raise HTTPException(415, f"That file is not really a {ext[1:].upper()}")
    os.makedirs(FILES_DIR, exist_ok=True)
    name = f"{t.id}-{uuid.uuid4().hex}{ext}"
    from app.services import filestore            # 28 O: encrypted at rest
    filestore.write(os.path.join(FILES_DIR, name), data)
    ev = dict(t.evidence or {})
    ev["file"] = {"name": (file.filename or name)[:120], "stored": name, "size": len(data)}
    t.evidence = ev
    db.commit()
    log_action(db, "journey_task_file", current_user.id, {"task": t.title, "file": ev["file"]["name"]}, request=request,
               resource_type="journey_task", resource_id=t.id)
    return svc.task_view(t)


@router.get("/tasks/{task_id}/file")
def task_file_get(task_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    t = _task(db, task_id)
    if not _may_see(db, current_user, t.journey) or not _sees_evidence(db, current_user, t):
        raise HTTPException(404, "Task not found")
    f = (t.evidence or {}).get("file")
    path = os.path.join(FILES_DIR, os.path.basename(f["stored"])) if f else None
    if not path or not os.path.exists(path):
        raise HTTPException(404, "No file on this task")
    return filestore.send(path, filename=f["name"])


@router.post("/run")
def run_now(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return svc.run_daily(db)


# ─────────────────────────────────────────────────────────────── journeys

@router.get("")
def list_journeys(kind: Optional[str] = None, status: Optional[str] = "active", employee_id: Optional[int] = None,
                  q: Optional[str] = Query(None, max_length=60), db: Session = Depends(get_db),
                  current_user: Employee = Depends(get_current_user)):
    from app.models.candidate import Candidate
    query = (db.query(Journey).outerjoin(Employee, Journey.employee_id == Employee.id)
             .outerjoin(Candidate, Journey.candidate_id == Candidate.id))
    if current_user.role != "admin":
        from app.core.dependencies import team_member_ids
        query = query.filter(or_(Journey.employee_id.in_([current_user.id, *team_member_ids(current_user, db)]),
                                 Candidate.reporting_manager_id == current_user.id))
        from app.services import exits
        hidden = exits.hidden_journey_ids(db)                  # 69: a confidential exit stays out of their lists
        if hidden:
            query = query.filter(Journey.id.notin_(hidden))
    if kind:
        query = query.filter(Journey.kind == kind)
    if status and status != "all":
        query = query.filter(Journey.status == status)
    if employee_id:
        query = query.filter(Journey.employee_id == employee_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(or_(Employee.name.ilike(like), Employee.employee_code.ilike(like), Candidate.name.ilike(like)))
    return [svc.journey_view(j, with_tasks=False, own=_is_subject(current_user, j))
            for j in query.order_by(Journey.anchor_date.desc()).limit(300)]


@router.post("", status_code=201)
def add_journey(payload: JourneyIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_admin)):
    p = _person(db, payload.employee_id, "employee")
    _person(db, payload.buddy_id, "buddy")
    if payload.buddy_id and payload.buddy_id == p.id:
        raise HTTPException(422, [{"loc": ["body", "buddy_id"], "msg": "Choose someone else as the buddy",
                                   "type": "value_error"}])
    tpl = _template(db, payload.template_id) if payload.template_id else None
    if tpl is not None and not tpl.is_active:
        raise HTTPException(409, "That template is switched off")
    j = svc.start(db, payload.kind, p, payload.anchor_date, tpl, payload.buddy_id, current_user.id, payload.note)
    log_action(db, "journey_started", current_user.id, {"employee": p.name, "template": j.template_name},
               request=request, resource_type="journey", resource_id=j.id)
    from app.services.notification_service import notify
    for pid in {t.assignee_id for t in j.tasks if t.assignee_id and t.assignee_id != current_user.id}:
        notify(db, pid, title="New tasks for a joiner", message=f"{p.name}'s {j.kind}: tasks for you from "
               f"{min(t.due_date for t in j.tasks if t.assignee_id == pid):%d %b}.", category="task",
               link=f"/journeys/{j.id}", created_by=current_user.id, commit=False)
    db.commit()
    return svc.journey_view(j)


@router.get("/{journey_id}")
def get_journey(journey_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    j = _journey(db, journey_id)
    if not _may_see(db, current_user, j):
        raise HTTPException(404, "Journey not found")
    own = _is_subject(current_user, j)
    v = svc.journey_view(j, own=own)         # Phase 5: the joiner sees only their steps and meetings, and counts
    if own:                     # the joiner sees their steps; HR's notes and evidence on the others stay with HR
        v["note"] = None
    for t in v["tasks"]:
        t["can_act"] = j.status == "active" and t["status"] == "open" and svc.can_act(db, current_user, db.get(JourneyTask, t["id"]))
        if own and (t.get("assignee") or {}).get("id") != current_user.id:
            t["note"], t["evidence"] = None, None
        elif t.get("evidence") and not _sees_evidence(db, current_user, db.get(JourneyTask, t["id"])):
            t["evidence"] = None                            # a buddy or another assignee: not others' files
    return v


def _is_subject(user: Employee, j: Journey) -> bool:
    """The person the journey is about, looking at it themselves (not as HR)."""
    return user.role != "admin" and j.employee_id == user.id


@router.put("/{journey_id}")
def update_journey(journey_id: int, payload: JourneyUpdate, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(get_current_user)):
    j = _journey(db, journey_id)
    is_hr = current_user.role == "admin"
    is_mgr = bool(j.employee_id and is_manager_of(current_user, j.employee_id, db))
    if not (is_hr or is_mgr):
        raise HTTPException(403, "Only HR or their manager can change this journey")
    if j.status != "active":
        raise HTTPException(409, f"This journey is {j.status}")
    data = payload.model_dump(exclude_unset=True)
    if "anchor_date" in data:
        if not is_hr:
            raise HTTPException(403, "Only HR can move the dates")
        svc.reschedule(db, j, payload.anchor_date)
    if "buddy_id" in data:
        b = _person(db, payload.buddy_id, "buddy")
        if b is not None and b.id == j.employee_id:
            raise HTTPException(400, "Choose someone else as the buddy")
        j.buddy_id = b.id if b else None
        svc.reassign_owners(db, j)
    if "note" in data:
        j.note = payload.note
    db.commit()
    log_action(db, "journey_updated", current_user.id, {"journey": j.id, **{k: str(v) for k, v in data.items()}},
               request=request, resource_type="journey", resource_id=j.id)
    return get_journey(journey_id, db, current_user)


@router.post("/{journey_id}/cancel")
def cancel_journey(journey_id: int, payload: NoteIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    j = _journey(db, journey_id)
    if j.status != "active":
        raise HTTPException(409, f"This journey is already {j.status}")
    if not payload.note.strip():
        raise HTTPException(422, [{"loc": ["body", "note"], "msg": "Say why it is cancelled", "type": "missing"}])
    j.status, j.note = "cancelled", payload.note.strip()[:300]
    db.commit()
    from app.services import helpdesk
    helpdesk.note_on_joiner_tickets(db, j, f"The onboarding was cancelled: {j.note}", close=True)   # Phase 5
    log_action(db, "journey_cancelled", current_user.id, {"journey": j.id, "note": j.note}, request=request,
               resource_type="journey", resource_id=j.id)
    return svc.journey_view(j)
