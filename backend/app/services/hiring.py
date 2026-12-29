"""Phase 11 D: Day 1. A candidate who is *ready* becomes an employee, by itself at
00:05 site time on the joining day (run_due, every 5 minutes), or when HR presses
Hire now. HR can also postpone the day; the journey's dates move with it.

One transaction makes the employee from the verified pre-boarding data, through the
same checks and the same code as the bulk import (services/bulk_import), so the rules
are identical: the record, the next code from the entity's series, a temporary
password that must be changed at the first sign-in (on a one-time login sheet), the
joining date, site / shift from that day / line / manager, bank and IDs. The
candidate becomes *hired* and their journeys move to the employee.

After that commit, each follow-up runs on its own, so one failing never undoes the
hire: face enrolment from the 3 verified photos, the punch machine, PPE prepared
before Day 1, the webhooks and a welcome message. A step that fails becomes a task
on the joiner's onboarding journey ("Face enrolment failed: retry"), with the reason.

The temporary password is only on the login sheet, never in a WhatsApp message: the
message log keeps each text, and HR can read it.
"""
import json
import logging
import re
from datetime import date, datetime, time, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.candidate import Candidate
from app.models.employee import Employee
from app.models.hiring import EmployeeCodeSeries
from app.models.journey import Journey, JourneyTask
from app.models.location import Location

log = logging.getLogger(__name__)

HIRE_AT = time(0, 5)                     # site time on the joining day
PREFIX_RE = re.compile(r"^[A-Z0-9]{1,12}$")
FAILED_TITLE = "Day-1 hire did not happen"
CODE_SERIES_LINK = "/organisation?tab=entities"     # where the code series are set up

WELCOME = {
    "en": "welcome to {company}! Your first day is {day} at {site}. Sign in to the HR app with {login}; "
          "HR gives you your temporary password.",
    "hi": "{company} में आपका स्वागत है! आपका पहला दिन {day} को {site} में है। HR ऐप में {login} से साइन इन करें; "
          "टेम्पररी पासवर्ड HR देगा।",
    "ar": "أهلاً بك في {company}! يومك الأول {day} في {site}. سجّل الدخول إلى تطبيق الموارد البشرية باستخدام {login}؛ "
          "ستعطيك الموارد البشرية كلمة المرور المؤقتة.",
    "mr": ("{company} मध्ये तुमचे स्वागत आहे! तुमचा पहिला दिवस {day} रोजी {site} येथे आहे. HR ॲपमध्ये {login} ने "
           "साइन इन करा; तात्पुरता पासवर्ड HR देईल."),
    "ta": ("{company}-க்கு வரவேற்கிறோம்! உங்கள் முதல் நாள் {day}, இடம் {site}. HR ஆப்பில் {login} மூலம் "
           "உள்நுழையவும்; தற்காலிக கடவுச்சொல்லை HR தரும்."),
    "te": ("{company} కి స్వాగతం! మీ మొదటి రోజు {day}, {site} లో. HR యాప్‌లో {login} తో సైన్ ఇన్ చేయండి; "
           "తాత్కాలిక పాస్‌వర్డ్ HR ఇస్తారు."),
    "kn": ("{company} ಗೆ ಸ್ವಾಗತ! ನಿಮ್ಮ ಮೊದಲ ದಿನ {day} ರಂದು {site} ನಲ್ಲಿ. HR ಆ್ಯಪ್‌ಗೆ {login} ಮೂಲಕ ಸೈನ್ ಇನ್ ಮಾಡಿ; "
           "ತಾತ್ಕಾಲಿಕ ಪಾಸ್‌ವರ್ಡ್ ಅನ್ನು HR ನೀಡುತ್ತಾರೆ."),
    "bn": ("{company}-তে আপনাকে স্বাগত! আপনার প্রথম দিন {day}, {site}-এ। HR অ্যাপে {login} দিয়ে সাইন ইন করুন; "
           "অস্থায়ী পাসওয়ার্ড HR দেবে।"),
    "ml": ("{company}-ലേക്ക് സ്വാഗതം! നിങ്ങളുടെ ആദ്യ ദിവസം {day}, {site}-ൽ. {login} ഉപയോഗിച്ച് HR ആപ്പിൽ സൈൻ ഇൻ "
           "ചെയ്യൂ; താൽക്കാലിക പാസ്‌വേഡ് HR തരും."),
    "ur": ("{company} میں خوش آمدید! آپ کا پہلا دن {day} کو {site} پر ہے۔ HR ایپ میں {login} سے سائن ان کریں؛ "
           "عارضی پاس ورڈ HR دے گا۔"),
}


# ─────────────────────────────────────────────────────────────── code series

def format_code(s: EmployeeCodeSeries, seq: int, year: int) -> str:
    n = str(seq).zfill(max(1, min(8, s.digits or 4)))
    return f"{s.prefix}-{year}-{n}" if s.with_year else f"{s.prefix}-{n}"


def series_view(s: EmployeeCodeSeries | None, entity, today: date | None = None, db: Session | None = None) -> dict:
    """With `db`, next_code is the code the next hire really gets (one already in use is skipped)."""
    today = today or date.today()
    out = {"entity_id": entity.id, "entity": entity.name, "country": entity.country, "set": s is not None}
    if s is not None:
        seq = 1 if (s.with_year and s.year not in (None, today.year)) else (s.next_seq or 1)
        nxt = (next_code(db, entity.id, today, take=False) if db is not None else format_code(s, seq, today.year))             if s.is_active else None
        out.update(prefix=s.prefix, with_year=s.with_year, digits=s.digits, next_seq=s.next_seq,
                   is_active=s.is_active, next_code=nxt)
    return out


def next_code(db: Session, entity_id: int | None, today: date | None = None, take: bool = True) -> str | None:
    """The entity's next code, taken under a row lock (take=False: only what it would be).
    A number someone already typed by hand is skipped."""
    if entity_id is None:
        return None
    today = today or date.today()
    q = db.query(EmployeeCodeSeries).filter(EmployeeCodeSeries.entity_id == entity_id,
                                            EmployeeCodeSeries.is_active == True)  # noqa: E712
    s = (q.with_for_update() if take else q).first()
    if s is None:
        return None
    seq = s.next_seq or 1
    if s.with_year and s.year != today.year:
        seq = 1
    for _ in range(10000):
        code = format_code(s, seq, today.year)
        seq += 1
        if not db.query(Employee.id).execution_options(skip_scope=True).filter(Employee.employee_code == code).first():
            break
    if take:
        s.next_seq, s.year = seq, today.year
    return code


# ─────────────────────────────────────────────────────────────── checks

def _site(db: Session, c: Candidate) -> Location | None:
    return db.get(Location, c.location_id) if c.location_id else None


def _entity(db: Session, site: Location | None):
    from app.models.org import LegalEntity
    return db.get(LegalEntity, site.entity_id) if site is not None and site.entity_id else None


def _pb_data(db: Session, c: Candidate) -> dict:
    from app.services import preboarding
    pb = preboarding.get(db, c, create=False)
    return dict(pb.data or {}) if pb is not None else {}


def _row(db: Session, c: Candidate, code: str, existing: Employee | None) -> dict:
    """The candidate as a bulk-import row (the import sheet's columns)."""
    from app.models.agency import Agency
    from app.models.shift import Shift
    from app.models.shopfloor import ProductionLine
    data = _pb_data(db, c)
    personal, bank, ids = data.get("personal") or {}, data.get("bank") or {}, data.get("ids") or {}
    site = _site(db, c)
    ent = _entity(db, site)
    mgr = (db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == c.reporting_manager_id).first()
           if c.reporting_manager_id else None)
    shift = db.get(Shift, c.shift_id) if c.shift_id else None
    line = db.get(ProductionLine, c.line_id) if c.line_id else None
    agency = db.get(Agency, c.agency_id) if c.agency_id else None
    basis = c.pay_basis or "monthly"
    nationality = (ids.get("passport_country") or "").upper()[:2] or (ent.country if ent and ent.country == "IN" else "")
    row = {
        "employee_code": code, "name": (personal.get("name_as_id") or c.name or "").strip(),
        "email": (c.email or "") if existing is None or (c.email or "").lower() == (existing.email or "").lower() else "",
        "phone": c.phone or "", "role": "", "designation": c.designation or "", "department": c.department or "",
        "site": site.name if site else "", "manager_code": (mgr.employee_code or "") if mgr else "",
        "shift": shift.name if shift else "", "line": line.name if line else "", "agency": agency.name if agency else "",
        "employment_type": c.employment_type or "", "pay_basis": basis,
        "monthly_salary": c.monthly_salary if basis == "monthly" and c.monthly_salary is not None else "",
        "pay_rate": c.pay_rate if basis != "monthly" and c.pay_rate is not None else "",
        "join_date": c.joining_date.isoformat() if c.joining_date else "", "nationality": nationality,
        "language": c.language or "",
        "uan": ids.get("uan") or "", "pan": ids.get("pan") or "",
        "bank_name": bank.get("bank_name") or "", "bank_account": bank.get("account_number") or "",
        "bank_ifsc": bank.get("ifsc") or "", "iban": bank.get("iban") or "",
        "bank_routing_code": bank.get("branch_code") or "",                     # §79: Jamaica
        "trn": ids.get("trn") or "", "nis_number": ids.get("nis_number") or "",
        "payment_mode": "bank" if (bank.get("account_number") or bank.get("iban")) else "",
    }
    return row


def _existing(db: Session, c: Candidate) -> Employee | None:
    """A rejoiner: the old record is brought back (same code, new joining day)."""
    if not c.rejoin_of_id:
        return None
    return db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == c.rejoin_of_id).first()


def plan_for(db: Session, c: Candidate, take_code: bool):
    """(plan, code, missing custom-field labels, problems) for this candidate."""
    from app.services import bulk_import
    existing = _existing(db, c)
    site = _site(db, c)
    ent = _entity(db, site)
    problems = []
    code = existing.employee_code if existing is not None and existing.employee_code else None
    if code is None:
        code = next_code(db, ent.id if ent else None, take=take_code)
        if code is None:
            problems.append(f"Set an employee code series for {ent.name if ent else 'the site’s company'} "
                            "(Organisation → Entities & divisions → Employee codes → Set up)")
            code = "PENDING-CODE"
    from app.services import custom_fields
    plan = bulk_import.check(db, "employees", [(1, _row(db, c, code, existing))], skip_required_custom=True)
    # required custom fields the pre-boarding did not ask for: a follow-up task, not a refusal
    missing = [f.label for f in custom_fields.definitions(db) if f.required] if existing is None else []
    # The sheet updates a person it finds by email; a hire never does that, except to the
    # rejoiner named on the joiner (someone else's record would be overwritten).
    for _, action, d in plan.items:
        if action == "update" and (existing is None or d.get("existing") is None or d["existing"].id != existing.id):
            other = d.get("existing")
            problems.append(f"Email: already used by {other.name if other else 'another employee'}"
                            + (" (if they are rejoining, link the old record on the joiner)" if other else ""))
    for e in plan.errors:
        if e["column"] == "employee_code" and code == "PENDING-CODE":
            continue
        problems.append(f"{plan.labels.get(e['column'], _label(e['column']))}: {e['message']}")
    return plan, code, missing, problems


def _label(column: str) -> str:
    from app.services.bulk_import import KINDS
    return next((c["label"] for c in KINDS["employees"]["columns"] if c["key"] == column), column.replace("_", " "))


def check(db: Session, c: Candidate) -> dict:
    """What Hire now would do, without doing it (the Joiners page shows it)."""
    from app.services import preboarding
    r = preboarding.readiness(db, c)
    if c.status == "hired":
        return {"can_hire": False, "status": c.status, "employee_id": c.employee_id, "todo": [], "problems": []}
    plan, code, missing, problems = plan_for(db, c, take_code=False)
    todo = list(r["todo"]) if c.status != "ready" else []
    if c.status not in ("ready", "preboarding", "accepted"):
        todo.insert(0, f"{c.name} is {c.status}")
    return {"can_hire": c.status == "ready" and not problems, "status": c.status,
            "code": None if code == "PENDING-CODE" else code, "joining_date": c.joining_date.isoformat() if c.joining_date else None,
            "todo": todo, "problems": problems, "fill_in_later": missing,
            "code_series_link": CODE_SERIES_LINK if code == "PENDING-CODE" else None}


# ─────────────────────────────────────────────────────────────── the hire

def _today_at(db: Session, c: Candidate) -> datetime:
    from app.services import location_service
    site = _site(db, c)
    return location_service.now_in(site.timezone if site is not None and site.timezone
                                   else location_service.FALLBACK_TIMEZONE)


def hire(db: Session, candidate_id: int, by: Employee | None, request=None) -> dict:
    """Make the employee. `by` None: the Day-1 job."""
    from app.models.imports import ImportBatch
    from app.models.org import EmployeeIdDocument
    from app.services import bulk_import, journeys, secretbox
    from app.services.audit_service import log_action

    c = db.query(Candidate).filter(Candidate.id == candidate_id).with_for_update().first()
    if c is None:
        raise HTTPException(404, "Joiner not found")
    if c.status == "hired":
        raise HTTPException(409, f"{c.name} is already hired")
    if c.status != "ready":
        raise HTTPException(409, f"{c.name} is not ready to join yet ({c.status}): every pre-boarding check, the "
                                 "background check and the signed appointment letter come first")
    now_local = _today_at(db, c)
    today = now_local.date()
    if c.joining_date is None or c.joining_date > today:       # Hire now before the day: they join today
        moved_from = c.joining_date
        c.joining_date = today
        for j in _journeys_of(db, c):
            journeys.reschedule(db, j, today)
        from app.services import joiner_documents
        joiner_documents.refit(db, c)                          # Phase 5: the documents' due dates move too
    else:
        moved_from = None
    plan, code, missing, problems = plan_for(db, c, take_code=True)
    if problems:
        db.rollback()
        raise HTTPException(422, "Can't hire yet: " + "; ".join(problems))
    n, action, d = plan.items[0]
    _exact_placement(db, c, d)
    existing = d.get("existing")
    from app.services import internship as internships
    # an intern being converted to a job: the same person, still active, keeps their login
    converting = existing is not None and existing.is_active and internships.current(db, existing.id) is not None
    result = bulk_import._apply_employees(db, plan)
    emp = existing if existing is not None else db.get(Employee, result["new_ids"][0])
    creds = result["credentials"]
    if converting:
        creds = []
    elif existing is not None:                                 # a rejoiner: back, with a new password
        pw = bulk_import.temp_password()
        emp.hashed_password = bulk_import._hash_many([pw])[0]
        emp.must_change_password, emp.is_active = True, True
        creds = [{"code": emp.employee_code, "name": emp.name,
                  "login": emp.email if emp.has_email else emp.employee_code, "password": pw}]
    if c.reporting_manager_id and emp.reporting_manager_id != c.reporting_manager_id:
        emp.reporting_manager_id = c.reporting_manager_id     # a manager without a code is not on the sheet
    if c.grade_id:
        emp.grade_id = c.grade_id                              # Phase 5: the grade the joiner was hired on
    emp.join_date = datetime.combine(c.joining_date, datetime.min.time())
    data = _pb_data(db, c)
    consent = data.get("consent") or {}
    if consent.get("whatsapp_opt_in"):
        emp.whatsapp_opt_in = True
        emp.whatsapp_opt_in_at = _parse_dt(consent.get("at")) or datetime.utcnow()
    per = data.get("personal") or {}                          # Phase 14 F: address and emergency contact
    addr = {k: per.get(s) for k, s in (("line", "address"), ("city", "city"), ("state", "state"), ("pin", "postal_code"))
            if per.get(s)}
    em = {k: per.get(s) for k, s in (("name", "emergency_name"), ("relation", "emergency_relation"),
                                     ("phone", "emergency_phone")) if per.get(s)}
    if addr and not getattr(emp, "address", None):
        emp.address = addr
    if em and not getattr(emp, "emergency_contact", None):
        emp.emergency_contact = em
    emp.date_of_birth = emp.date_of_birth or _parse_d(per.get("dob"))          # Phase 16 B: birthdays in the feed
    if per.get("gender") in ("female", "male", "other"):                        # 28 J: PT rules only
        emp.gender = emp.gender or per["gender"]
    try:                                                                         # 28 M: family members
        from app.services import benefits
        db.flush()
        benefits.from_preboarding(db, emp, data.get("nominees", {}).get("nominees") if isinstance(data.get("nominees"), dict)
                                  else data.get("nominees") or [])
    except Exception:  # noqa: BLE001  (never stops a joining)
        pass
    ids = data.get("ids") or {}
    for kind, number, expiry in (("passport", ids.get("passport_no"), ids.get("passport_expiry")),
                                 ("visa", ids.get("visa_no"), ids.get("visa_expiry")),
                                 ("national_id", ids.get("national_id"), None)):
        if number:
            from app.services.vault import apply_category_defaults
            db.add(apply_category_defaults(db, EmployeeIdDocument(          # §77: restricted / review by category
                employee_id=emp.id, kind=kind, number=str(number)[:60],
                issuing_country=(ids.get("passport_country") or None) if kind == "passport" else None,
                expiry_date=_parse_d(expiry), notes="From pre-boarding (Day 1)", created_by=by.id if by else None)))
    c.status, c.employee_id = "hired", emp.id
    from app.services import joiner_documents, joiner_policies, signer_forms
    joiner_documents.at_hire(db, c, emp)                       # Phase 5: what is still owed goes to My Documents
    joiner_policies.at_hire(db, c, emp)                        # §77: policies accepted on the join link
    signer_forms.at_hire(db, c, emp)                           # and the forms they signed to their vault
    from app.services import disclosures
    disclosures.at_hire(db, emp)                               # §80 D7: the on-joining disclosure forms
    if getattr(c, "salary_structure_id", None) and (c.pay_basis or "monthly") == "monthly":   # 26 D: as offered
        from app.models.salary import EmployeeStructure
        y, m = c.joining_date.year, c.joining_date.month
        row = (db.query(EmployeeStructure).filter(EmployeeStructure.employee_id == emp.id, EmployeeStructure.from_year == y,
                                                  EmployeeStructure.from_month == m).first())
        if row is None:
            db.add(EmployeeStructure(employee_id=emp.id, structure_id=c.salary_structure_id, from_year=y, from_month=m,
                                     overrides={}, note="From the offer (Day 1)", created_by=by.id if by else None))
        else:
            row.structure_id = c.salary_structure_id
    check = None
    if not converting:                          # Phase 5: Payroll checks pay, bank and IDs before payroll pays them
        from app.services import payroll_checks, preboarding
        pb = preboarding.get(db, c, create=False)
        checked_by = [((pb.sections or {}).get(k) or {}).get("by") for k in ("bank", "ids")] if pb else []
        check = payroll_checks.open_for(db, emp, "hire", [*checked_by, by.id if by else None], candidate=c,
                                        audit=False)
    intern_days =internships.on_converted(db, emp, c.joining_date) if converting else None
    if not converting and (c.employment_type or "") == "intern":     # an intern joiner: their internship
        internships.create(db, emp, track=getattr(c, "internship_track", None) or "intern",
                           start_date=c.joining_date, end_date=getattr(c, "internship_end", None),
                           mentor_id=getattr(c, "mentor_id", None), college=getattr(c, "college", None),
                           # the joiner's monthly amount is the stipend ("unpaid" or no amount: unpaid)
                           stipend=(c.monthly_salary if (c.pay_basis or "") in ("stipend", "monthly")
                                    and c.monthly_salary else None),
                           by=by, commit=False)
    moved = []
    for j in _journeys_of(db, c):
        j.employee_id = emp.id
        j.employee = emp
        db.flush()
        journeys.reassign_owners(db, j)
        moved.append(j)
    batch = ImportBatch(kind="hire", file_name=f"Day 1: {emp.name}"[:200], status="done", mode="hire",
                        created_count=1 if existing is None else 0, updated_count=0 if existing is None else 1,
                        skipped_count=0, created_by=by.id if by else None, finished_at=datetime.utcnow(),
                        credentials=secretbox.seal(json.dumps(creds)) if creds else None)
    db.add(batch)
    db.flush()
    log_action(db, "employee_hired", by.id if by else None,
               {"candidate_id": c.id, "employee_id": emp.id, "employee_code": emp.employee_code,
                "joining_date": c.joining_date.isoformat(), "by": "hr" if by else "day1_job",
                "rejoin": existing is not None and not converting, "converted_intern": bool(converting),
               "moved_from": moved_from.isoformat() if moved_from else None,
               "payroll_check": check.id if check is not None else None},
               request=request, resource_type="employee", resource_id=emp.id)
    db.commit()
    db.refresh(emp)

    followups = _after_hire(db, c, emp, moved[0] if moved else None, missing, by, intern_days)
    _tell_hr(db, "Hired", f"{emp.name} ({emp.employee_code}) is an employee from {c.joining_date:%d %b %Y}. "
                          "The login sheet is ready (Employees → Bulk import → History)"
                          + (f"; {len(followups)} follow-up(s) on the journey" if followups else "") + ".",
             f"/employees/{emp.id}", exclude=by.id if by else None)
    return {"employee_id": emp.id, "employee_code": emp.employee_code, "name": emp.name,
            "login": creds[0]["login"] if creds else None, "batch_id": batch.id,
            "joining_date": c.joining_date.isoformat(), "rejoin": existing is not None,
            "journey_id": moved[0].id if moved else None, "followups": followups}


def _exact_placement(db: Session, c: Candidate, d: dict) -> None:
    """The sheet finds sites and shifts by name; the candidate has the exact ones (two
    companies can each have a "General" shift)."""
    from app.models.agency import Agency
    from app.models.shift import Shift
    from app.models.shopfloor import ProductionLine
    if c.location_id:
        d["site"] = db.get(Location, c.location_id)
    if c.shift_id:
        d["shift"] = db.get(Shift, c.shift_id)
    if c.line_id:
        d["line"] = db.get(ProductionLine, c.line_id)
    if c.agency_id:
        d["agency"] = db.get(Agency, c.agency_id)


def _journeys_of(db: Session, c: Candidate) -> list[Journey]:
    return (db.query(Journey).filter(Journey.candidate_id == c.id, Journey.status == "active")
            .order_by(Journey.id).all())


def _parse_dt(v) -> datetime | None:
    try:
        return datetime.fromisoformat(str(v)) if v else None
    except ValueError:
        return None


def _parse_d(v) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


# ─────────────────────────────────────────────────────────────── after the hire

def _after_hire(db: Session, c: Candidate, emp: Employee, j: Journey | None, missing: list[str],
                by: Employee | None, intern_days: int | None = None) -> list[dict]:
    """Each step on its own; a failure becomes a follow-up task. Returns the follow-ups."""
    out = []

    def step(name, fn):
        try:
            res = fn()
            if res:
                out.append(res)
        except Exception as e:  # noqa: BLE001  (one step never stops the others, nor undoes the hire)
            db.rollback()
            log.exception("Day-1 %s for employee %s", name, emp.id)
            out.append(followup(db, emp, j, f"{name} failed: retry", _plain(name, e),
                                action="retry_face" if name == "Face enrolment" else None))

    converted = intern_days is not None                              # already enrolled, kitted and on the machine
    if not converted:
        step("Face enrolment", lambda: _enrol_face(db, c, emp, j))
    step("Probation", lambda: _probation(db, emp, intern_days))     # Phase 12 (interns: none; converted: shorter)
    step("PPE issue", lambda: _issue_ppe(db, emp, j))
    step("Asset handover", lambda: _issue_assets(db, c, emp))
    if not converted:
        step("Punch machine", lambda: _punch_machine(db, emp, j))
    if missing:
        out.append(followup(db, emp, j, "Fill in: " + ", ".join(missing),
                            "Required details the pre-boarding did not ask for (Employees → Edit)."))
    step("Webhooks", lambda: _webhooks(db, c, emp))
    step("Referral bonus", lambda: _referral_joined(db, c, emp))    # 29 F: the application's referral is joined
    if not converted:
        step("Welcome message", lambda: _welcome(db, emp))
    return [x for x in out if x]


def _plain(step: str, e: Exception) -> str:
    """Why a follow-up step failed, in words for HR (no internal addresses or error class names)."""
    text = str(e) or e.__class__.__name__
    if step == "Face enrolment":
        if "reach" in text.lower() or "connect" in text.lower() or "timed out" in text.lower():
            return "The face model could not be reached. Press Retry now when it is back (Face Attendance shows its state)."
        return "The face model did not accept the photos. Press Retry now, or register the face on Face Attendance."
    return re.sub(r"https?://\S+", "the service", text)[:300]


def followup(db: Session, emp: Employee, j: Journey | None, title: str, help_: str, owner: str = "hr",
             action: str | None = None) -> dict:
    """A task on the joiner's journey (due today); without a journey, HR gets a notification."""
    from app.services import journeys
    today = date.today()
    if j is None:
        _tell_hr(db, title, f"{emp.name}: {help_}", f"/employees/{emp.id}")
        return {"title": title, "help": help_, "task_id": None}
    sort = max([t.sort for t in j.tasks] or [0]) + 1
    t = JourneyTask(journey_id=j.id, sort=sort, title=title[:200], owner=owner, type="checklist", required=True,
                    help=help_[:500], config={"followup": True, "action": action, "employee_id": emp.id},
                    offset_days=(today - j.anchor_date).days, due_date=today,
                    assignee_id=journeys.resolve(db, owner, emp, j))
    db.add(t)
    if j.status == "completed":
        j.status, j.completed_at = "active", None
    db.commit()
    return {"title": t.title, "help": t.help, "task_id": t.id}


def _enrol_face(db: Session, c: Candidate, emp: Employee, j: Journey | None) -> dict | None:
    from app.models.location import Location
    from app.services import face_model, preboarding
    site = db.get(Location, emp.location_id) if emp.location_id else None
    if site is not None and (site.punch_method or "face") == "button":     # 45: a button-punch office needs no face
        return None
    faces = sorted([f for f in preboarding.files(db, c) if f.kind == "face" and (f.check or {}).get("ok") is not False],
                   key=lambda f: f.slot or 0)
    if not faces:
        return followup(db, emp, j, "Register the face", "There are no checked face photos from pre-boarding: "
                        "register them on Face Attendance so the cameras know them.", action="retry_face")
    images = []
    for f in faces[:3]:
        from app.services import filestore                      # 28 O: decrypted
        images.append((f.name or f"face{f.slot}.jpg", filestore.read(preboarding.file_path(f)),
                       f.content_type or "image/jpeg"))
    face_model.register(db, emp.email, emp.name, images, replace=True)
    return None


def retry_face(db: Session, t: JourneyTask, by: Employee) -> JourneyTask:
    """The follow-up's Retry: enrol again, and mark it done when it works."""
    from app.services import journeys
    emp_id = (t.config or {}).get("employee_id") or (t.journey.employee_id if t.journey else None)
    emp = db.get(Employee, emp_id) if emp_id else None
    c = db.query(Candidate).filter(Candidate.employee_id == emp_id).first() if emp_id else None
    if emp is None or c is None:
        raise HTTPException(409, "No pre-boarding photos for this person: register the face on Face Attendance")
    try:
        res = _enrol_face(db, c, emp, None)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, _plain("Face enrolment", e)) from e
    if res is not None:
        raise HTTPException(409, res["help"])
    return journeys.complete(db, t, by, note="Enrolled from the pre-boarding photos")


def _probation(db: Session, emp: Employee, intern_days: int | None = None) -> None:
    """Phase 12: on probation from the joining day (the plan: check-ins and the decision).
    An intern has no probation; a converted intern's is shorter by the internship (min 30 days)."""
    from app.services import internship, probation
    db.refresh(emp)
    if internship.current(db, emp.id) is not None:
        return None
    if emp.employment_status != "probation" or not db.query(probation.ProbationReview.id).filter(
            probation.ProbationReview.employee_id == emp.id, probation.ProbationReview.status == "open").first():
        probation.start(db, emp, shorten_days=intern_days or 0)
    return None


def _issue_ppe(db: Session, emp: Employee, j: Journey | None) -> None:
    """PPE prepared before Day 1 (issue_on_day_1): the PPE issue rows now."""
    from app.models.shopfloor import PPEIssue
    if j is None:
        return None
    for t in j.tasks:
        ev = dict(t.evidence or {})
        if t.type != "issue_ppe" or not ev.get("issue_on_day_1"):
            continue
        ids = []
        for item in ev.get("prepared") or []:
            row = PPEIssue(employee_id=emp.id, item=str(item.get("item") or "")[:60] or "PPE",
                           size=item.get("size"), quantity=int(item.get("quantity") or 1), issued_on=date.today(),
                           notes=f"Journey: {j.template_name} (prepared before Day 1)"[:200], issued_by=t.done_by)
            db.add(row)
            db.flush()
            ids.append(row.id)
        ev["ppe_issue_ids"], ev["issue_on_day_1"] = ids, False
        t.evidence = ev
    db.commit()
    return None


def _issue_assets(db: Session, c: Candidate, emp: Employee) -> None:
    """Assets kept for the joiner before Day 1 (issue_on_day_1): handed over now, by the person who kept them."""
    from app.models.asset import Asset
    from app.services import assets
    tasks = (db.query(JourneyTask).join(Journey).filter(Journey.candidate_id == c.id, Journey.status != "cancelled",
                                                         JourneyTask.type == "issue_asset").all())
    for t in tasks:
        j = t.journey
        ev = dict(t.evidence or {})
        if t.type != "issue_asset" or not ev.get("issue_on_day_1") or not ev.get("asset_id"):
            continue
        a, by = db.get(Asset, int(ev["asset_id"])), db.get(Employee, t.done_by) if t.done_by else None
        ev["issue_on_day_1"] = False                     # off first: assign() refuses an asset still kept
        t.evidence = ev
        db.flush()
        if a is None or by is None:
            raise HTTPException(409, f"{ev.get('asset_tag') or 'The asset'} could not be handed over: hand it over on Assets")
        assets.assign(db, by, a, emp.id, note=f"Journey: {j.template_name} (kept before Day 1)"[:300])
    db.commit()
    return None


def _punch_machine(db: Session, emp: Employee, j: Journey | None) -> dict | None:
    """A site with a punch machine: give them a device user ID and ask Admin to add it
    to the machine (the machine is set up by hand; ADMS only sends punches)."""
    from app.models.device import BiometricDevice
    has_machine = db.query(BiometricDevice.id).filter(BiometricDevice.location_id == emp.location_id).first()
    if not emp.location_id or not has_machine:
        return None
    if not emp.device_user_id:
        pin = str(emp.id)
        taken = db.query(Employee.id).execution_options(skip_scope=True).filter(Employee.device_user_id == pin).first()
        if taken is None:
            emp.device_user_id = pin
            db.commit()
    return followup(db, emp, j, "Add to the punch machine",
                    f"Enrol {emp.name} on the site's punch machine with user ID {emp.device_user_id or '(set one on Employees)'}, "
                    "so their fingerprint / face punches count.", owner="admin")


def _webhooks(db: Session, c: Candidate, emp: Employee) -> None:
    from app.services import webhooks
    data = webhooks.employee_data(emp)
    webhooks.emit(db, "employee.created", data)
    webhooks.emit(db, "employee.hired", {**data, "candidate_id": c.id,
                                         "joining_date": c.joining_date.isoformat() if c.joining_date else None})
    return None


def _referral_joined(db: Session, c: Candidate, emp: Employee) -> None:
    from app.services import referrals
    referrals.on_joined(db, c, emp)
    return None


def _welcome(db: Session, emp: Employee) -> None:
    from app.services import messaging
    lang = emp.language if emp.language in WELCOME else "en"
    site = db.get(Location, emp.location_id) if emp.location_id else None
    from app.services import org_scope
    text = WELCOME[lang].format(company=org_scope.letterhead(org_scope.entity_of(db, emp))["name"], day=f"{emp.join_date:%d %b %Y}" if emp.join_date else "",
                                site=site.name if site else "", login=emp.email if emp.has_email else emp.employee_code)
    messaging.notify_employee(db, emp, "hr_message", message=text)
    return None


def _tell_hr(db: Session, title: str, message: str, link: str, exclude: int | None = None) -> None:
    from app.services import journeys
    from app.services.notification_service import notify
    for h in journeys.hr_heads(db):
        if h.id != exclude:
            notify(db, h.id, title=title, message=message, category="task", link=link, commit=False)
    db.commit()


# ─────────────────────────────────────────────────────────────── postpone and the Day-1 job

def postpone(db: Session, c: Candidate, new_day: date, reason: str, by: Employee, request=None) -> Candidate:
    from app.services import journeys
    from app.services.audit_service import log_action
    if c.status not in ("accepted", "preboarding", "ready"):
        raise HTTPException(409, f"{c.name} is {c.status}: only a joiner who accepted can be moved")
    today = _today_at(db, c).date()
    if new_day < today:
        raise HTTPException(422, [{"loc": ["body", "joining_date"], "msg": "Choose today or a later day", "type": "value_error"}])
    if new_day > today + timedelta(days=366):
        raise HTTPException(422, [{"loc": ["body", "joining_date"], "msg": "Choose a day within the next year",
                                   "type": "value_error"}])
    if c.joining_date and new_day == c.joining_date:
        raise HTTPException(422, [{"loc": ["body", "joining_date"], "msg": "That is already the joining day", "type": "value_error"}])
    if not (reason or "").strip():
        raise HTTPException(422, [{"loc": ["body", "reason"], "msg": "Say why the day moves", "type": "missing"}])
    old = c.joining_date
    c.joining_date = new_day
    for j in _journeys_of(db, c):
        journeys.reschedule(db, j, new_day)
    from app.services import helpdesk, joiner_documents, preboarding
    joiner_documents.refit(db, c)                              # Phase 5: the documents' due dates move too
    for j in _journeys_of(db, c):
        helpdesk.note_on_joiner_tickets(db, j, f"The joining day moved to {new_day:%d %b %Y}")
    preboarding.extend_links(db, c)          # the link keeps working until 30 days after the new day (11 C)
    log_action(db, "joining_postponed", by.id, {"candidate_id": c.id, "from": old.isoformat() if old else None,
                                                "to": new_day.isoformat(), "reason": reason.strip()[:300]},
               request=request, resource_type="candidate", resource_id=c.id)
    db.commit()
    db.refresh(c)
    return c


def due(db: Session, c: Candidate, now_local: datetime | None = None) -> bool:
    now_local = now_local or _today_at(db, c)
    if c.status != "ready" or c.joining_date is None:
        return False
    today = now_local.date()
    return c.joining_date < today or (c.joining_date == today and now_local.time() >= HIRE_AT)


def run_due(db: Session) -> dict:
    """Every 5 minutes: hire the ready joiners whose day has come (00:05 site time)."""
    out = {"hired": 0, "failed": 0}
    soon = date.today() + timedelta(days=1)                 # a site east of the server can be a day ahead
    ids = [i for (i,) in db.query(Candidate.id).filter(Candidate.status == "ready", Candidate.joining_date <= soon)]
    for cid in ids:
        c = db.get(Candidate, cid)
        if c is None or not due(db, c):
            continue
        try:
            hire(db, cid, None)
            out["hired"] += 1
        except Exception as e:  # noqa: BLE001
            db.rollback()
            out["failed"] += 1
            detail = e.detail if isinstance(e, HTTPException) else str(e)
            log.warning("Day-1 hire of candidate %s failed: %s", cid, detail)
            _tell_once(db, c, f"{c.name} was not hired on the joining day: {detail}")
    return out


def _tell_once(db: Session, c: Candidate, message: str) -> None:
    """At most one notice a day per joiner (the job runs every 5 minutes)."""
    from app.models.notification import Notification
    link = f"/joiners/{c.id}"
    since = datetime.utcnow() - timedelta(hours=20)
    if db.query(Notification.id).filter(Notification.title == FAILED_TITLE, Notification.link == link,
                                        Notification.created_at >= since).first():
        return
    _tell_hr(db, FAILED_TITLE, message[:480], link)
