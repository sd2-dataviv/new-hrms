"""Internships and apprenticeships (roadmap §11, decided 2026-11-14).

create          an internship for an employee (HR, or Day 1 for an intern joiner): the
                dates, mentor, college, stipend (pay basis "stipend", or "unpaid"), and the
                review plan: a mid and a final review, or one every 30 days and a final one
                for stints longer than 90 days.
update          dates (an extension is kept in `history`), mentor, college, stipend; open
                reviews follow a new end date.
set_goals       3-8 learning goals (the mentor or HR).
submit_review   the mentor rates learning, quality, attitude and attendance 1-5, marks each
                goal achieved / partly / not, comments; the attendance summary is kept.
complete        HR: completed; the completion certificate is made, signed by HR and released
                on Documents (decided: automatic). The person is "exited"; payroll pays
                nothing after the last day; their login stays 30 days so they can download
                the certificate, then the daily job switches it off.
end_early       HR, with a reason; the certificate is optional.
convert         HR: "offer a job". A joiner (11 B) is made for the same person (rejoin_of_id =
                them); the Day-1 hire keeps their login and code, ends the internship as
                converted and shortens probation by the internship's length (at least 30 days).
leave_days      interns: no paid leave unless the company gives casual days a month;
                apprentices: the Apprenticeship Rules' casual and medical leave (advisor).
run_daily       review reminders and escalation, "ending in 7 days" to HR, unregistered
                apprentice contracts after 30 days, logins off 30 days after the end.

The intern sees dates, mentor, goals and the outcome, never ratings or comments.
"""
import logging
import math
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.internship import (GOAL_OUTCOMES, RATING_KEYS, TRACKS, ApprenticeSite, Internship, InternshipGoal,
                                   InternshipReview)

log = logging.getLogger(__name__)
OPEN = ("planned", "active")
ENDED = ("completed", "ended_early")
LOGIN_DAYS_AFTER_END = 30
# Apprenticeship Rules 1992 (India): leave a year of training (an advisor should confirm)
APPRENTICE_LEAVE = {"casual": 12.0, "sick": 15.0, "earned": 0.0}


def _err(field: str, msg: str):
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _today() -> date:
    return date.today()


def current(db: Session, emp_id: int, statuses=OPEN) -> Internship | None:
    return (db.query(Internship).filter(Internship.employee_id == emp_id, Internship.status.in_(statuses))
            .order_by(Internship.start_date.desc()).first())


def latest(db: Session, emp_id: int) -> Internship | None:
    return db.query(Internship).filter(Internship.employee_id == emp_id).order_by(Internship.id.desc()).first()


# ─────────────────────────────────────────────────────────────── create / change

def _check_dates(start: date, end: date | None):
    if end is not None and end <= start:
        raise _err("end_date", "The end is after the start")
    if end is not None and (end - start).days > 3 * 365 + 1:
        raise _err("end_date", "At most 3 years")


def _check_mentor(db: Session, mentor_id: int | None, emp: Employee):
    if mentor_id is None:
        return
    m = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == mentor_id).first()
    if m is None or not m.is_active:
        raise _err("mentor_id", "Choose an active employee as the mentor")
    if m.id == emp.id:
        raise _err("mentor_id", "Choose someone else as the mentor")


def create(db: Session, emp: Employee, *, track: str = "intern", start_date: date | None = None,
           end_date: date | None = None, mentor_id: int | None = None, college: dict | None = None,
           college_reports: bool = False, stipend: float | None = None, trade: str | None = None,
           contract_no: str | None = None, note: str | None = None, by: Employee | None = None,
           commit: bool = True) -> Internship:
    if track not in TRACKS:
        raise _err("track", "Intern or apprentice")
    if current(db, emp.id):
        raise HTTPException(409, f"{emp.name} already has an internship that is not finished")
    if emp.employment_type == "full_time" or emp.employment_status == "probation" or emp.confirmed_on is not None:
        raise HTTPException(409, f"{emp.name} is a permanent employee: an internship is for interns and apprentices")
    if end_date is None:
        raise _err("end_date", "The day the internship ends")
    start = start_date or (emp.join_date.date() if isinstance(emp.join_date, datetime) else emp.join_date) or _today()
    if not (_today() - timedelta(days=366) <= start <= _today() + timedelta(days=366)):
        raise _err("start_date", "Within a year from today")
    joined = emp.join_date.date() if isinstance(emp.join_date, datetime) else emp.join_date
    if joined and start < joined:
        raise _err("start_date", f"On or after the joining day ({joined:%d %b %Y})")
    _check_dates(start, end_date)
    _check_mentor(db, mentor_id, emp)
    if stipend is not None and stipend < 0:
        raise _err("stipend", "Zero (unpaid) or more")
    i = Internship(employee_id=emp.id, track=track, status="planned" if start > _today() else "active",
                   start_date=start, end_date=end_date, mentor_id=mentor_id, college=_college(college),
                   college_reports=bool(college_reports), stipend=stipend or None, trade=(trade or None),
                   contract_no=(contract_no or None), note=(note or None), history=[],
                   created_by=by.id if by else None)
    db.add(i)
    emp.employment_type = "intern"
    if stipend is not None or not (emp.monthly_salary or emp.pay_rate):
        _apply_pay(emp, stipend)                            # blank: the pay they have now stays
    try:
        db.flush()
    except IntegrityError:                                # another tab added one at the same moment
        db.rollback()
        raise HTTPException(409, f"{emp.name} already has an internship that is not finished")
    _plan(db, i)
    if commit:
        db.commit()
        db.refresh(i)
    return i


def _college(c: dict | None) -> dict | None:
    if not c:
        return None
    keys = ("name", "course", "coordinator_name", "coordinator_email")
    out = {k: str(c.get(k) or "").strip()[:120] or None for k in keys}
    return out if any(out.values()) else None


def _apply_pay(emp: Employee, stipend: float | None) -> None:
    """A stipend, or unpaid (0 or none)."""
    if stipend:
        emp.pay_basis, emp.monthly_salary, emp.pay_rate = "stipend", float(stipend), None
    else:
        emp.pay_basis, emp.monthly_salary, emp.pay_rate = "unpaid", 0.0, None


def _plan(db: Session, i: Internship) -> None:
    """Cancel what is open and make the reviews again from the dates."""
    for r in db.query(InternshipReview).filter(InternshipReview.internship_id == i.id, InternshipReview.status == "open"):
        r.status = "cancelled"
    if i.end_date is None:
        return
    today = _today()
    days = (i.end_date - i.start_date).days
    if days <= 90:
        dues = [("mid", i.start_date + timedelta(days=days // 2))]
    else:
        dues = [("monthly", i.start_date + timedelta(days=n)) for n in range(30, days - 14, 30)]
    dues.append(("final", i.end_date))
    done = {(r.kind, r.due_date) for r in db.query(InternshipReview)
            .filter(InternshipReview.internship_id == i.id, InternshipReview.status == "submitted")}
    for kind, due in dues:
        if (kind, due) in done or (due < today and kind != "final"):
            continue                       # nothing made already late (as in probation)
        db.add(InternshipReview(internship_id=i.id, kind=kind, due_date=max(due, today)))
    db.flush()


def update(db: Session, i: Internship, by: Employee, **f) -> Internship:
    if i.status not in OPEN:
        raise HTTPException(409, f"This internship is {i.status.replace('_', ' ')}")
    emp = i.employee
    hist = list(i.history or [])
    stamp = {"at": datetime.utcnow().isoformat(timespec="seconds"), "by": by.name}
    if "end_date" in f and f["end_date"] != i.end_date:
        new = f["end_date"]
        _check_dates(i.start_date, new)
        if new is not None and new < _today():
            raise _err("end_date", "Today or later (to end it now, use End early or Complete)")
        reason = (f.get("reason") or "").strip()
        if i.end_date is not None and new is not None and new > i.end_date and len(reason) < 3:
            raise _err("reason", "Say why it is extended")
        hist.append({**stamp, "what": "extended" if (i.end_date and new and new > i.end_date) else "end date",
                     "from": i.end_date.isoformat() if i.end_date else None,
                     "to": new.isoformat() if new else None, "reason": reason or None})
        i.end_date = new
        _plan(db, i)
    if "mentor_id" in f and f["mentor_id"] != i.mentor_id:
        _check_mentor(db, f["mentor_id"], emp)
        hist.append({**stamp, "what": "mentor", "from": i.mentor_id, "to": f["mentor_id"]})
        i.mentor_id = f["mentor_id"]
    if "stipend" in f and (f["stipend"] or None) != i.stipend:
        if f["stipend"] is not None and f["stipend"] < 0:
            raise _err("stipend", "Zero (unpaid) or more")
        hist.append({**stamp, "what": "stipend", "from": i.stipend, "to": f["stipend"] or None})
        i.stipend = f["stipend"] or None
        _apply_pay(emp, i.stipend)
    for k in ("trade", "contract_no", "note"):
        if k in f:
            setattr(i, k, (f[k] or "").strip() or None)
    if "contract_registered_on" in f:
        i.contract_registered_on = f["contract_registered_on"]
    if "college" in f:
        i.college = _college(f["college"])
    if "college_reports" in f:
        i.college_reports = bool(f["college_reports"])
    i.history = hist
    db.commit()
    db.refresh(i)
    return i


# ─────────────────────────────────────────────────────────────── who may

def is_hr(user: Employee) -> bool:
    return user.role == "admin"


def may_see(db: Session, user: Employee, i: Internship) -> bool:
    """HR, the mentor, the intern's manager; the intern sees their own (without ratings)."""
    if is_hr(user) or i.mentor_id == user.id or i.employee_id == user.id:
        return True
    from app.core.dependencies import team_member_ids
    return i.employee_id in team_member_ids(user, db)


def may_review(db: Session, user: Employee, i: Internship) -> bool:
    if user.id == i.employee_id:
        return False
    if is_hr(user) or i.mentor_id == user.id:
        return True
    if i.mentor_id is None:                                    # no mentor: their manager
        from app.core.dependencies import team_member_ids
        return i.employee_id in team_member_ids(user, db)
    return False


def get(db: Session, iid: int, user: Employee) -> Internship:
    i = db.get(Internship, iid)
    if i is None or not may_see(db, user, i):
        raise HTTPException(404, "Internship not found")
    return i


# ─────────────────────────────────────────────────────────────── goals and reviews

def set_goals(db: Session, i: Internship, user: Employee, titles: list[str]) -> Internship:
    if not may_review(db, user, i):
        raise HTTPException(403, "Only the mentor or HR sets the goals")
    clean = [t.strip()[:200] for t in titles if t and t.strip()]
    if not 1 <= len(clean) <= 8:
        raise _err("goals", "1 to 8 goals")
    if len(set(x.lower() for x in clean)) != len(clean):
        raise _err("goals", "Each goal once")
    old = {g.title.lower(): g for g in i.goals}
    keep = []
    for n, t in enumerate(clean):
        g = old.get(t.lower())
        if g is None:
            g = InternshipGoal(title=t)
        g.sort, g.title = n, t
        keep.append(g)
    i.goals = keep
    db.commit()
    db.refresh(i)
    return i


def submit_review(db: Session, rid: int, user: Employee, ratings: dict, goals: dict | None,
                  comment: str | None) -> InternshipReview:
    r = db.get(InternshipReview, rid)
    if r is None or not may_see(db, user, r.internship):
        raise HTTPException(404, "Review not found")
    i = r.internship
    if not may_review(db, user, i):
        raise HTTPException(403, "Only the mentor or HR fills this in")
    if r.status != "open":
        raise HTTPException(409, f"This review is already {r.status}")
    errs, clean = [], {}
    for k in RATING_KEYS:
        v = (ratings or {}).get(k)
        if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 5:
            errs.append({"loc": ["body", "ratings", k], "msg": "Choose 1 to 5", "type": "value_error"})
        else:
            clean[k] = v
    marks = {}
    ids = {g.id for g in i.goals}
    for gid, v in (goals or {}).items():
        try:
            gid = int(gid)
        except (TypeError, ValueError):
            continue
        if gid in ids:
            if v not in GOAL_OUTCOMES:
                errs.append({"loc": ["body", "goals", str(gid)], "msg": "Achieved, partly or not achieved",
                             "type": "value_error"})
            else:
                marks[gid] = v
    if r.kind == "final" and i.goals and set(marks) != ids:
        for g in i.goals:
            if g.id not in marks:
                errs.append({"loc": ["body", "goals", str(g.id)], "msg": "Mark this goal", "type": "missing"})
    if errs:
        raise HTTPException(422, errs)
    from app.services import probation
    r.ratings, r.goals, r.comment = clean, {str(k): v for k, v in marks.items()} or None, ((comment or "").strip()[:1000] or None)
    r.attendance = probation.attendance_summary(db, i.employee, i.start_date, min(r.due_date, _today()))
    r.status, r.submitted_by, r.submitted_at = "submitted", user.id, datetime.utcnow()
    for g in i.goals:
        if g.id in marks:
            g.outcome = marks[g.id]
    db.commit()
    return r


# ─────────────────────────────────────────────────────────────── the end

def _finish(db: Session, i: Internship, status: str, day: date, reason: str | None, by: Employee) -> None:
    i.status, i.actual_end, i.end_reason = status, day, reason
    for r in db.query(InternshipReview).filter(InternshipReview.internship_id == i.id, InternshipReview.status == "open"):
        r.status = "cancelled"
    if status in ENDED:
        i.employee.employment_status = "exited"
    i.history = list(i.history or []) + [{"at": datetime.utcnow().isoformat(timespec="seconds"), "by": by.name,
                                          "what": status, "to": day.isoformat(), "reason": reason}]


def complete(db: Session, i: Internship, hr: Employee, request=None) -> Internship:
    if i.status not in OPEN:
        raise HTTPException(409, f"This internship is {i.status.replace('_', ' ')}")
    day = min(_today(), i.end_date) if i.end_date else _today()
    if i.end_date and _today() < i.end_date - timedelta(days=7):
        raise HTTPException(409, f"It ends on {i.end_date:%d %b %Y}: complete it in its last week, or end it early")
    _finish(db, i, "completed", day, None, hr)
    db.commit()
    _certificate(db, i, hr, request)
    _emit(db, "internship.ended", i)
    return i


def end_early(db: Session, i: Internship, hr: Employee, reason: str, certificate: bool, request=None) -> Internship:
    if i.status not in OPEN:
        raise HTTPException(409, f"This internship is {i.status.replace('_', ' ')}")
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise _err("reason", "Say why it ends early")
    _finish(db, i, "ended_early", _today(), reason[:500], hr)
    db.commit()
    if certificate:
        _certificate(db, i, hr, request)
    _emit(db, "internship.ended", i)
    return i


def _summary(db: Session, i: Internship) -> tuple[str, float | None]:
    from app.services import probation
    goals = [g for g in i.goals]
    done = sum(1 for g in goals if g.outcome == "achieved")
    part = sum(1 for g in goals if g.outcome == "partly")
    att = probation.attendance_summary(db, i.employee, i.start_date, i.actual_end or _today())
    worked = att["present"] + att["late"] + att["half_day"] * 0.5
    days = worked + att["absent"]
    pct = round(100 * worked / days) if days and worked else None    # no punches at all: leave it off
    marked = any(g.outcome for g in goals)              # not marked (no final review): leave the line out
    text = (f"Learning goals: {done} of {len(goals)} achieved" + (f", {part} partly" if part else "") + "."
            if goals and marked else "")
    return text, pct


def _certificate(db: Session, i: Internship, hr: Employee, request) -> None:
    """The completion certificate, signed by HR and released (decided: automatic)."""
    from app.models.document import Document
    from app.routers import documents
    try:
        goals, pct = _summary(db, i)
        final = (db.query(InternshipReview).filter(InternshipReview.internship_id == i.id,
                                                   InternshipReview.kind == "final",
                                                   InternshipReview.status == "submitted").first())
        note = " ".join(x for x in (goals, f"Attendance: {pct}%." if pct is not None else "") if x)
        req = documents.DocumentRequest(
            employee_id=i.employee_id, document_type="internship_certificate",
            start_date=i.start_date.strftime("%d %B %Y"),
            last_working_day=(i.actual_end or i.end_date or _today()).strftime("%d %B %Y"),
            position=("Apprentice" + (f" ({i.trade})" if i.trade else "")) if i.track == "apprentice" else "Intern",
            note=note or None, remarks=(final.comment if final and final.comment else None))
        documents.generate_document(req, request, db, hr)
        doc = (db.query(Document).filter(Document.employee_id == i.employee_id,
                                         Document.document_type == "internship_certificate")
               .order_by(Document.id.desc()).first())
        if doc is not None:
            documents.sign_document(doc.id, request, db, hr)
            documents.publish_document(doc.id, request, db, hr)
            i.certificate_id = doc.id
            db.commit()
    except Exception:  # noqa: BLE001  (the end stands; HR can make the certificate on Documents)
        db.rollback()
        log.exception("internship certificate %s", i.id)


def convert(db: Session, i: Internship, hr: Employee, joining_date: date, designation: str | None,
            department: str | None, employment_type: str = "full_time") -> int:
    """Offer a job: a joiner for the same person; HR then makes and sends the offer (Joiners)."""
    from app.models.candidate import Candidate
    if i.status not in OPEN:
        raise HTTPException(409, f"This internship is {i.status.replace('_', ' ')}")
    if i.converted_candidate_id:
        c = db.get(Candidate, i.converted_candidate_id)
        if c is not None and c.status not in ("declined", "expired", "dropped"):
            raise HTTPException(409, "A job offer for them is already under way (Joiners)")
    if joining_date < _today():
        raise _err("joining_date", "Today or later")
    if employment_type not in ("full_time", "part_time", "contract"):
        raise _err("employment_type", "Full time, part time or contract")
    emp = i.employee
    if len((designation or emp.designation or "").strip()) < 2:      # the joiner's job is required (NOT NULL)
        raise _err("designation", "Type the job they are offered")
    if not emp.location_id:
        raise HTTPException(409, f"Set {emp.name}'s site first (Employees)")
    c = Candidate(name=emp.name, phone=emp.phone or "", email=emp.email if emp.has_email else None,
                  location_id=emp.location_id, department=department or emp.department,
                  designation=(designation or emp.designation or "").strip() or None,
                  reporting_manager_id=emp.reporting_manager_id or i.mentor_id, line_id=emp.line_id,
                  employment_type=employment_type, pay_basis="monthly", joining_date=joining_date,
                  source="internship", rejoin_of_id=emp.id, language=emp.language or "en", status="selected",
                  notes=f"Converted from internship #{i.id}")
    if not c.phone:
        raise HTTPException(409, f"Add {emp.name}'s mobile number first (Employees): the offer link goes there")
    db.add(c)
    db.flush()
    i.converted_candidate_id = c.id
    i.history = list(i.history or []) + [{"at": datetime.utcnow().isoformat(timespec="seconds"), "by": hr.name,
                                          "what": "job offer started", "to": joining_date.isoformat()}]
    db.commit()
    return c.id


def on_converted(db: Session, emp: Employee, joining: date) -> int | None:
    """Day 1 of the job (services/hiring): the internship ends as converted. Returns the days
    the internship lasted (probation is shortened by them)."""
    i = current(db, emp.id)
    if i is None:
        return None
    i.status, i.actual_end = "converted", joining - timedelta(days=1)
    for r in db.query(InternshipReview).filter(InternshipReview.internship_id == i.id, InternshipReview.status == "open"):
        r.status = "cancelled"
    i.history = list(i.history or []) + [{"at": datetime.utcnow().isoformat(timespec="seconds"), "by": "Day 1",
                                          "what": "converted", "to": joining.isoformat()}]
    db.flush()
    _emit(db, "internship.ended", i)
    return max(0, (i.actual_end - i.start_date).days + 1)


# ─────────────────────────────────────────────────────────────── leave and pay

def leave_days(db: Session, employee_id: int, kind: str, year: int) -> float | None:
    """None: not an intern (the usual rules). Else the days for `kind` this year."""
    i = (db.query(Internship).filter(Internship.employee_id == employee_id, Internship.status.in_(OPEN))
         .order_by(Internship.id.desc()).first())
    if i is None:
        return None
    y0, y1 = date(year, 1, 1), date(year, 12, 31)
    a, b = max(i.start_date, y0), min(i.end_date or y1, y1)
    months = max(0, math.ceil(((b - a).days + 1) / 30.4)) if b >= a else 0
    if i.track == "apprentice":
        per_year = APPRENTICE_LEAVE.get(kind)
        return None if per_year is None else round(per_year * min(months, 12) / 12, 1)
    if kind == "casual":
        from app.services import india_compliance, org_scope
        rules = india_compliance.rules_of(org_scope.entity_of(db, i.employee))
        return round(float(rules.get("intern_casual_days_per_month") or 0) * months, 1)
    return 0.0 if kind in ("earned", "sick") else None


def last_paid_day(db: Session, emp: Employee) -> date | None:
    """Payroll pays nothing after an ended internship's last day."""
    i = (db.query(Internship).filter(Internship.employee_id == emp.id, Internship.status.in_(ENDED))
         .order_by(Internship.id.desc()).first())
    return i.actual_end if i is not None and emp.employment_status == "exited" else None


# ─────────────────────────────────────────────────────────────── apprentices

def apprentice_seats(db: Session) -> list[dict]:
    """Per site: the workforce, apprentices, the quota band and its %."""
    from app.models.location import Location
    settings_ = {s.location_id: s for s in db.query(ApprenticeSite)}
    out = []
    for loc in db.query(Location).filter(Location.is_active == True).order_by(Location.name):  # noqa: E712
        staff = db.query(Employee.id).filter(Employee.location_id == loc.id, Employee.is_active == True).count()  # noqa: E712
        app_ids = [i.employee_id for i in db.query(Internship).join(Employee, Employee.id == Internship.employee_id)
                   .filter(Internship.track == "apprentice", Internship.status.in_(OPEN), Employee.location_id == loc.id)]
        s = settings_.get(loc.id)
        pct = s.quota_percent if s else 2.5
        n = len(app_ids)
        if staff >= 30:                                   # the Act's band is a duty from 30 workers (an advisor confirms)
            allowed = math.floor(staff * pct / 100)
            minimum = math.ceil(staff * 2.5 / 100)
            status = "below" if n < minimum else "above" if n > allowed else "ok"
        else:                                             # under 30: optional, still at most 15 %
            allowed, minimum = math.floor(staff * 15 / 100), 0
            status = "above" if n > allowed else "optional"
        out.append({"location_id": loc.id, "site": loc.name, "workforce": staff, "apprentices": n,
                    "quota_percent": pct, "allowed": allowed, "minimum": minimum,
                    "stipend_floors": (s.stipend_floors if s else {}) or {}, "status": status})
    return out


def stipend_floor_warning(db: Session, i: Internship) -> str | None:
    if i.track != "apprentice" or not i.stipend:
        return None
    s = db.query(ApprenticeSite).filter(ApprenticeSite.location_id == i.employee.location_id).first()
    if s is None or not s.stipend_floors:
        return None
    year = 1 + max(0, (_today() - i.start_date).days // 365)
    floor = (s.stipend_floors or {}).get(str(year))
    if floor and i.stipend < float(floor):
        return f"The stipend {i.stipend:,.0f} is below the floor for training year {year} ({float(floor):,.0f})"
    return None


# ─────────────────────────────────────────────────────────────── the daily job

def run_daily(db: Session, today: date | None = None) -> dict:
    from app.services import journeys
    from app.services.notification_service import notify
    today = today or _today()
    out = {"reminders": 0, "escalations": 0, "ending": 0, "contracts": 0, "logins_off": 0, "started": 0}
    cache: dict = {}
    for i in db.query(Internship).filter(Internship.status == "planned", Internship.start_date <= today):
        i.status = "active"
        out["started"] += 1
    for r in db.query(InternshipReview).filter(InternshipReview.status == "open", InternshipReview.due_date <= today):
        i = r.internship
        emp = i.employee
        if emp is None or not emp.is_active or i.status not in OPEN:
            continue
        who = i.mentor_id or emp.reporting_manager_id
        heads = journeys.hr_for(db, emp, cache)
        what = {"mid": "Mid-internship review", "final": "Final internship review"}.get(r.kind, "Internship review")
        link = f"/interns/{i.id}?review={r.id}"
        if r.due_date == today and r.reminded < 1:
            for pid in ([who] if who else heads):
                notify(db, pid, title=f"{what} due today", message=f"{emp.name}.", category="task", link=link, commit=False)
            r.reminded, out["reminders"] = 1, out["reminders"] + 1
        elif r.due_date < today and r.reminded < 2:
            targets = set(heads)
            if who:
                targets.add(who)
                boss = db.get(Employee, who)
                if boss and boss.reporting_manager_id:
                    targets.add(boss.reporting_manager_id)
            for pid in targets:
                notify(db, pid, title=f"{what} overdue", message=f"{emp.name}: {(today - r.due_date).days} day(s) late.",
                       category="task", link=link, commit=False)
            r.reminded, out["escalations"] = 2, out["escalations"] + 1
    soon = today + timedelta(days=7)
    for i in db.query(Internship).filter(Internship.status.in_(OPEN), Internship.end_date == soon):
        for pid in journeys.hr_for(db, i.employee, cache):
            notify(db, pid, title="Internship ends in 7 days", category="task", link=f"/interns/{i.id}", commit=False,
                   message=f"{i.employee.name} ({i.track}) ends on {i.end_date:%d %b}: the final review, then complete "
                           "it, extend it or offer a job.")
        out["ending"] += 1
    for i in db.query(Internship).filter(Internship.track == "apprentice", Internship.status.in_(OPEN),
                                         Internship.contract_registered_on.is_(None),
                                         Internship.start_date == today - timedelta(days=30)):
        for pid in journeys.hr_for(db, i.employee, cache):
            notify(db, pid, title="Apprentice contract not registered", category="task", link=f"/interns/{i.id}",
                   commit=False, message=f"{i.employee.name} started 30 days ago: register the contract on the "
                                         "apprenticeship portal and enter its number.")
        out["contracts"] += 1
    cutoff = today - timedelta(days=LOGIN_DAYS_AFTER_END)
    for i in db.query(Internship).filter(Internship.status.in_(ENDED), Internship.actual_end <= cutoff):
        e = i.employee
        if e is not None and e.is_active and e.employment_status == "exited":
            e.is_active = False
            out["logins_off"] += 1
    db.commit()
    return out


# ─────────────────────────────────────────────────────────────── views

def review_view(r: InternshipReview, full: bool = True) -> dict:
    out = {"id": r.id, "kind": r.kind, "due_date": r.due_date.isoformat(), "status": r.status,
           "overdue": r.status == "open" and r.due_date < _today(),
           "submitted_at": r.submitted_at.isoformat() if r.submitted_at else None}
    if full:
        out.update(ratings=r.ratings, goals=r.goals, comment=r.comment, attendance=r.attendance)
    return out


def view(db: Session, i: Internship, user: Employee | None = None, full: bool = True) -> dict:
    """full=False: the intern themselves (no ratings, comments or internal notes)."""
    emp = i.employee
    m = i.mentor
    reviews = (db.query(InternshipReview).filter(InternshipReview.internship_id == i.id)
               .order_by(InternshipReview.due_date, InternshipReview.id).all())
    days_left = (i.end_date - _today()).days if i.end_date and i.status in OPEN else None
    # Stage 3: the stipend is pay: the intern and HR with pay access, not the mentor or the manager
    from app.services import field_security
    pay = user is None or field_security.can_see(db, user, "monthly_salary", emp.id)
    out = {"id": i.id, "track": i.track, "status": i.status, "start_date": i.start_date.isoformat(),
           "end_date": i.end_date.isoformat() if i.end_date else None,
           "actual_end": i.actual_end.isoformat() if i.actual_end else None, "days_left": days_left,
           "employee": {"id": emp.id, "name": emp.name, "employee_code": emp.employee_code,
                        "designation": emp.designation, "department": emp.department, "location_id": emp.location_id},
           "mentor": {"id": m.id, "name": m.name} if m else None, "college": i.college,
           "stipend": i.stipend if pay else None, "trade": i.trade, "certificate_id": i.certificate_id,
           "goals": [{"id": g.id, "title": g.title, "outcome": g.outcome} for g in i.goals],
           "converted_candidate_id": i.converted_candidate_id}
    if full:
        out.update(note=i.note, college_reports=i.college_reports, contract_no=i.contract_no,
                   contract_registered_on=i.contract_registered_on.isoformat() if i.contract_registered_on else None,
                   history=i.history or [], end_reason=i.end_reason,
                   reviews=[review_view(r) for r in reviews],
                   can_review=bool(user and may_review(db, user, i)),
                   final_done=any(r.kind == "final" and r.status == "submitted" for r in reviews),
                   warning=stipend_floor_warning(db, i) if pay else None)
    else:
        out["reviews"] = [review_view(r, False) for r in reviews if r.status != "cancelled"]
    return out


def _emit(db: Session, event: str, i: Internship) -> None:
    try:
        from app.services import webhooks
        webhooks.emit(db, event, {**webhooks.employee_data(i.employee), "track": i.track, "status": i.status,
                                  "start_date": i.start_date.isoformat(),
                                  "end_date": (i.actual_end or i.end_date).isoformat() if (i.actual_end or i.end_date) else None})
    except Exception:  # noqa: BLE001
        log.exception("event %s", event)
