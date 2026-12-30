"""§82 (phase 16): the client's SOP settings in one step (scripts/sop_settings.py).

Each area compares what is saved with the SOPs: `plan` lists the differences, `apply` makes them and audits each
area. Values (switches, days, ages) are set; what HR builds (a form, a template, an interview form of its own) is
added when missing and never replaced. Running it again changes nothing.
"""
from __future__ import annotations

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.dependencies import hr_role
from app.models.disclosure import DisclosureForm
from app.models.employee import Employee
from app.models.journey import JourneyStep, JourneyTemplate
from app.models.org import LegalEntity
from app.models.probation import COUNTRY_DEFAULTS, ProbationPolicy
from app.services import disclosures, exit_details, exits, joiner_documents, journeys
from app.services import recruit_core as rc
from app.services.audit_service import log_action

# Recruitment SOP
RECRUIT = {"advert_approval": True, "booking_notice_hours": 48, "hire_question": "yes_no", "offer_reply_days": 3}
CHANNELS = [{"name": "Sunday Gleaner", "kind": "newspaper", "run_days": 7},
            {"name": "caribbeanjobs.com", "kind": "job_board", "run_days": 7}]
# Onboarding SOP (steps by grade wait for the client's levels: question 31)
PROBATION = {"length_days": 90, "checkin_days": [30, 60], "early_reminder_days": 14}
ONBOARDING_NAME = "Staff (Onboarding SOP)"
_s = journeys._s
ONBOARDING_STEPS = [
    _s("Background check", "security", -10, help_="Send the job application form, the two references and the photo "
       "to Security & Surveillance."),
    _s("User access ticket: email and system accounts", "it", -5),
    _s("ID card from The ID Man", "hr", -5, help_="Send the joiner's photo, name and job title to The ID Man."),
    _s("Business cards from Paperboy Ja.", "hr", -5, required=False, help_="For roles that need business cards."),
    _s("Building access pass from Sagicor Property", "hr", -3),
    _s("Laptop, desk and furniture", "it", -3, "issue_asset"),
    _s("Choose a buddy and plan the first week", "manager", -3),
    _s("Read and accept the company policies", "employee", 0, "acknowledge",
       text="I have read the HR policies and the code of conduct."),
    _s("Payroll new-hire check", "payroll", 0,
       help_="TRN, NIS number, bank details and pay grade checked before the first payroll."),
    _s("First-week check-in", "buddy", 7),
    _s("30-day review", "manager", 30),
    _s("Assign a parking space and sticker", "hr", -3, required=False,
       help_="Dumfries Road lot: HR assigns it; the Sagicor building: tell Sagicor's Estate Officer."),
    _s("Introduce the joiner to all staff", "hr", 0,
       help_="The New Employee Notice by e-mail to all staff; the details to Graphics for the digital signage."),
    _s("Arrange the orientation training sessions", "hr", -3,
       help_="Regulatory Compliance gives the schedule: AML, POCA, responsible gaming, product and terminal training, "
             "the Draw Studio and data centre observations."),
    _s("Meet the SVP - HR & Admin on the first day", "hr", 0),
    _s("Introduction tour of the building", "hr", 0),
    _s("IT orientation: devices, set-up and logon", "it", 0),
    _s("Department orientation with the manager", "manager", 0),
    _s("Meet the Chairman after the first month", "hr", 30, required=False),
]
# the joiner's documents (key, label, required, days after joining, vault kind, restricted)
ONBOARDING_DOCUMENTS = [
    {"key": "photo", "label": "Passport-size photo", "required": True, "due_days": 0, "vault_kind": "other"},
    {"key": "national_id", "label": "Valid photo ID (national ID, driver's licence or passport)", "required": True,
     "due_days": 0, "vault_kind": "national_id"},
    {"key": "trn_card", "label": "TRN card (copy)", "required": True, "due_days": 0, "vault_kind": "trn_card"},
    {"key": "nis_card", "label": "NIS card (copy)", "required": True, "due_days": 0, "vault_kind": "nis_card"},
    {"key": "education", "label": "Educational qualifications (copies)", "required": True, "due_days": 0,
     "vault_kind": "degree"},
    {"key": "reference_1", "label": "Professional letter of recommendation (first)", "required": True, "due_days": 0,
     "vault_kind": "other"},
    {"key": "reference_2", "label": "Professional letter of recommendation (second)", "required": True, "due_days": 0,
     "vault_kind": "other"},
    {"key": "birth_certificate", "label": "Birth certificate (copy)", "required": True, "due_days": 0,
     "vault_kind": "birth_certificate"},
    {"key": "marriage_cert", "label": "Marriage certificate (if married)", "required": False, "due_days": 0,
     "vault_kind": "marriage_certificate"},
    {"key": "police_record", "label": "Police record", "required": True, "due_days": 42,
     "vault_kind": "police_verification", "restricted": True},
    {"key": "previous_p45", "label": "P45 from the previous employer (if any)", "required": False, "due_days": 0,
     "vault_kind": "previous_p45"},
    {"key": "vehicle_docs", "label": "Motor vehicle documents: fitness, registration, insurance (travelling officers)",
     "required": False, "due_days": 0, "vault_kind": "vehicle_documents"},
]
# Offboarding SOP
RETIREMENT = {"male": 65, "female": 60}
# HR and Security use cases: both forms on joining and on the first business day of January; the connected-party
# form stays off until the client names who fills it in (question 32)
DISCLOSURES = {"related": True, "connected": False}


def _change(area: str, item: str, now, new) -> dict:
    return {"area": area, "item": item, "now": now, "new": new}


def _audit(db: Session, by: Employee, ent: LegalEntity, area: str, changes: list[dict]) -> None:
    log_action(db, "sop_settings_applied", by.id, {"area": area, "entity_id": ent.id, "changes": changes},
               resource_type="settings", resource_id=ent.id)


# ─────────────────────────────────────────────────────────────── who and which company

def pick_entity(db: Session, ref: str | None) -> LegalEntity:
    """The company by id or name; none given: the only Jamaican one."""
    rows = db.query(LegalEntity).filter(LegalEntity.is_active == True).order_by(LegalEntity.id).all()  # noqa: E712
    listed = ", ".join(f"{e.id} {e.name} ({e.country})" for e in rows) or "none"
    if ref:
        hit = next((e for e in rows if str(e.id) == ref.strip() or e.name.lower() == ref.strip().lower()), None)
        if hit is None:
            raise ValueError(f"No active company {ref!r}. Companies: {listed}")
        return hit
    jm = [e for e in rows if e.country == "JM"]
    if len(jm) != 1:
        raise ValueError(f"Give --entity (id or name). Companies: {listed}")
    return jm[0]


def check_by(db: Session, email: str | None) -> Employee:
    """The full-HR person the audit names."""
    if not email:
        raise ValueError("Give --by <email of a full-HR person>: the audit names them")
    e = db.query(Employee).filter(func.lower(Employee.email) == email.strip().lower()).first()
    if e is None or not e.is_active or hr_role(e) != "full":
        raise ValueError(f"{email} is not an active full-HR person")
    return e


# ─────────────────────────────────────────────────────────────── the areas

def _recruit(db: Session, ent: LegalEntity, by: Employee | None) -> tuple[list, list]:
    cur = rc.settings_of(db)
    changes = [_change("Hiring", k, cur[k], v) for k, v in RECRUIT.items() if cur[k] != v]
    have = list(cur["posting_channels"] or [])
    add = [c for c in CHANNELS if c["name"].lower() not in {h["name"].lower() for h in have}]
    if add:
        changes.append(_change("Hiring", "posting_channels", [h["name"] for h in have],
                               [h["name"] for h in have + add]))
    if by and changes:
        rc.save_settings(db, {**RECRUIT, "posting_channels": rc.clean_posting_channels(have + add)})
        _audit(db, by, ent, "Hiring", changes)
    return changes, []


def _probation(db: Session, ent: LegalEntity, by: Employee | None) -> tuple[list, list]:
    p = (db.query(ProbationPolicy).filter(ProbationPolicy.entity_id == ent.id,
                                          ProbationPolicy.employment_type.is_(None)).first())
    if p is None:
        changes = [_change("Probation", k, None, v) for k, v in PROBATION.items()]
    else:
        changes = [_change("Probation", k, getattr(p, k), v) for k, v in PROBATION.items()
                   if (list(getattr(p, k) or []) if k == "checkin_days" else getattr(p, k)) != v]
    if by and changes:
        if p is None:
            _, ext, notice = COUNTRY_DEFAULTS.get(ent.country or "IN", (180, 90, 15))
            p = ProbationPolicy(entity_id=ent.id, employment_type=None, max_extension_days=ext, notice_days=notice,
                                decision_lead_days=7, is_active=True)
            db.add(p)
        for k, v in PROBATION.items():
            setattr(p, k, list(v) if isinstance(v, list) else v)
        _audit(db, by, ent, "Probation", changes)
    return changes, []


def _onboarding(db: Session, ent: LegalEntity, by: Employee | None) -> tuple[list, list]:
    t = next((t for t in db.query(JourneyTemplate).filter(JourneyTemplate.kind == "onboarding",
                                                          JourneyTemplate.name == ONBOARDING_NAME)
              if (t.conditions or {}).get("entity_id") == ent.id), None)
    have = {s.title.lower() for s in t.steps} if t else set()
    missing = [s for s in ONBOARDING_STEPS if s["title"].lower() not in have]
    check = next((s for s in t.steps if s.title.lower() == "background check" and s.owner == "hr"), None) if t else None
    docs = joiner_documents.clean_items(t.documents) if t else []
    new_docs = [d for d in joiner_documents.clean_items(ONBOARDING_DOCUMENTS) if d["key"] not in {x["key"] for x in docs}]
    changes = []
    if missing:
        changes.append(_change("Onboarding", f"{ONBOARDING_NAME}: steps", len(have) if t else None,
                               [s["title"] for s in missing]))
    if check is not None:                                      # the first runs' default: Security does it (the SOP)
        changes.append(_change("Onboarding", f"{ONBOARDING_NAME}: Background check owner", "hr", "security"))
    if new_docs:
        changes.append(_change("Onboarding", f"{ONBOARDING_NAME}: documents", len(docs) if t else None,
                               [d["label"] for d in new_docs]))
    if not changes:
        return [], []
    if by:
        if t is None:
            t = JourneyTemplate(kind="onboarding", name=ONBOARDING_NAME, conditions={"entity_id": ent.id},
                                description=f"{ent.name}: the Onboarding SOP's steps.", created_by=by.id)
            db.add(t)
            db.flush()
        last = max((s.sort for s in t.steps), default=0)
        for i, s in enumerate(missing):
            t.steps.append(JourneyStep(sort=last + (i + 1) * 10, **{**s, "config": dict(s["config"])}))
        if check is not None:
            check.owner = "security"
        t.documents = docs + new_docs                          # HR's own documents are kept
        _audit(db, by, ent, "Onboarding", changes)
    return changes, ["Steps by grade (home and vehicle tracking, company vehicle, credit card) wait for the grade "
                     "levels (question 31)."]


def _exit(db: Session, ent: LegalEntity, by: Employee | None) -> tuple[list, list]:
    cur = exits.settings_of(db)
    changes, notes, values = [], [], {}
    ages = cur["retirement_ages_by_gender"].get(str(ent.id), {})
    if ages != RETIREMENT:
        changes.append(_change("Exits", "retirement_ages_by_gender", ages or None, RETIREMENT))
        values["retirement_ages_by_gender"] = {str(ent.id): dict(RETIREMENT)}
    form = exit_details.clean_form(exit_details.SOP_INTERVIEW_FORM)
    if cur["interview_form"] is None:
        changes.append(_change("Exits", "interview_form", None, form["name"]))
        values["interview_form"] = exit_details.SOP_INTERVIEW_FORM
    elif cur["interview_form"] != form:
        notes.append("Kept HR's own exit interview form.")
    if not cur["counselling"]["text"] and not cur["counselling"]["file"]:
        notes.append("The redundancy counselling information is the client's to give (question 33).")
    if by and values:
        exits.save_settings(db, values)
        _audit(db, by, ent, "Exits", changes)
    return changes, notes


def _disclosures(db: Session, ent: LegalEntity, by: Employee | None) -> tuple[list, list]:
    changes, notes = [], []
    for tpl in disclosures.SOP_TEMPLATES:
        on = DISCLOSURES[tpl["id"]]
        if db.query(DisclosureForm).filter(DisclosureForm.title == tpl["title"],
                                           DisclosureForm.entity_id == ent.id).first():
            continue
        changes.append(_change("Disclosures", tpl["title"], None, "on" if on else "off"))
        if by:
            disclosures.save_form(db, by, {"title": tpl["title"], "intro": tpl["intro"], "questions": tpl["questions"],
                                           "audience": "everyone", "on_joining": True, "yearly": "first_business_day",
                                           "yearly_month": 1, "entity_id": ent.id, "is_active": on})
        if not on:
            notes.append(f"{tpl['title']} is off: switch it on once the client names who fills it in (question 32).")
    if by and changes:
        _audit(db, by, ent, "Disclosures", changes)
    return changes, notes


AREAS = (_recruit, _probation, _onboarding, _exit, _disclosures)


def run(db: Session, ent: LegalEntity, by: Employee | None = None) -> dict:
    """by None: only list the differences; by a full-HR person: make them, each area audited."""
    changes, notes = [], []
    for area in AREAS:
        c, n = area(db, ent, by)
        changes += c
        notes += n
        if by:
            db.commit()
    return {"entity": {"id": ent.id, "name": ent.name, "country": ent.country}, "applied": by is not None,
            "changes": changes, "notes": notes}


def report(out: dict) -> str:
    e = out["entity"]
    head = f"{'Applied' if out['applied'] else 'Would change (dry run; --apply to save)'}: {e['name']} ({e['country']})"
    lines = [head] + [f"  {c['area']}: {c['item']}: {c['now']!r} -> {c['new']!r}" for c in out["changes"]]
    if not out["changes"]:
        lines.append("  Nothing to change: the SOP settings are in place.")
    return "\n".join(lines + [f"  Note: {n}" for n in out["notes"]])
