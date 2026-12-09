"""
Roadmap 29 F: employee referrals and the referral bonus as a pay input.

  internal_jobs(db)                    open vacancies an employee may refer for (public fields, bonus)
  refer(db, emp, data, resume)         a referral (not yourself, not an active employee; one referrer per vacancy)
  mine(db, emp) / hr_list(db)          the referrer's list (stage words only) / HR's list
  close(db, r, by)                     HR closes a referral (an unpaid bonus input is removed)
  on_joined(db, candidate, emp)        Day 1 (services/hiring.py): the referral is "joined", bonus due later
  run_due(db)                          daily: a due bonus becomes a PayInput for the referrer's next open month
                                       (if the joiner is still active); "bonus_paid" once that month is final

Statuses: submitted → joined → bonus_due (pay_input_id set) → bonus_paid; closed (HR, or the joiner left
before the bonus was due).
"""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.recruit import Application, Referral, Vacancy
from app.services import recruit_channels as ch
from app.services import recruit_core as rc

STAGE_WORDS = {"applied": "Received", "screening": "Being reviewed", "hr_review": "Being reviewed",
               "shortlisted": "Shortlisted", "interview": "Interviewing", "on_hold": "On hold",
               "selected": "Selected", "rejected": "Not selected", "withdrawn": "Withdrawn"}
STATUS_WORDS = {"joined": "Joined", "bonus_due": "Joined — bonus added to payroll",
                "bonus_paid": "Joined — bonus paid", "closed": "Closed"}


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def internal_jobs(db: Session) -> list[dict]:
    from app.models.location import Location
    out = []
    for v in (db.query(Vacancy).execution_options(skip_scope=True).filter(Vacancy.status == "open")
              .order_by(Vacancy.id.desc())):
        if not ch.is_open(v):
            continue
        loc = db.query(Location).execution_options(skip_scope=True).filter(Location.id == v.location_id).first()
        out.append({"id": v.id, "code": v.code, "title": v.title, "designation": v.designation,
                    "description": v.description, "i18n": v.i18n, "site": loc.name if loc else None,
                    "employment_type": v.employment_type, "openings": v.openings,
                    "experience_min": v.experience_min, "pay": rc.pay_text(v, "en"),
                    "closes_on": v.closes_on.isoformat() if v.closes_on else None,
                    "referral_bonus": v.referral_bonus, "currency": v.currency})
    return out


def _same_person(emp: Employee, phone: str | None, email: str | None) -> bool:
    tail = rc.digits(phone)[-10:]
    return bool((len(tail) >= 7 and rc.digits(emp.phone)[-10:] == tail)
                or (email and (emp.email or "").lower() == email.strip().lower()))


def refer(db: Session, emp: Employee, *, vacancy_id: int, name: str, phone: str | None, email: str | None = None,
          note: str | None = None, resume: tuple[str, bytes, str | None] | None = None) -> Referral:
    v = db.query(Vacancy).execution_options(skip_scope=True).filter(Vacancy.id == vacancy_id).first()
    if v is None or not ch.is_open(v):
        raise _err("vacancy_id", "This job is not open for referrals")
    if not (name or "").strip():
        raise _err("name", "Their name, please")
    if not phone and not email:
        raise _err("phone", "Their phone number (or e-mail), please")
    phone, email = rc.check_contact(phone, email)
    if _same_person(emp, phone, email):
        raise _err("phone", "You can't refer yourself; apply on the careers page instead")
    if rc.current_employee(db, phone, email) is not None:
        raise _err("phone", "This person already works here; ask HR about an internal move")
    if resume:
        ch.validate_resume(resume[0], resume[1])
    found = rc.find_applicant(db, v.entity_id, phone, email)
    if found is not None:
        other = (db.query(Referral).filter(Referral.vacancy_id == v.id, Referral.applicant_id == found.id,
                                           Referral.status != "closed").first())
        if other is not None:
            if other.referrer_id == emp.id:
                return other
            raise HTTPException(409, "A colleague has already referred this person for this job")
        if (db.query(Application.id).execution_options(skip_scope=True)
                .filter(Application.vacancy_id == v.id, Application.applicant_id == found.id).first()):
            raise HTTPException(409, "Already applied: this person applied for this job before the referral")
    a, made = rc.upsert_applicant(db, v.entity_id, name=name, phone=phone, email=email, source="referral",
                                  referrer_id=emp.id, by=emp.id, source_detail=f"Referred by {emp.name}"[:150])
    if not made and a.referrer_id is None:
        a.referrer_id = emp.id
    if resume:
        ch.store_resume(db, a, resume[0], resume[1], resume[2])
    app, _ = rc.apply(db, a, v, source="referral", by=emp.id)
    r = Referral(entity_id=v.entity_id, vacancy_id=v.id, applicant_id=a.id, application_id=app.id,
                 referrer_id=emp.id, note=(note or "").strip()[:500] or None, status="submitted",
                 bonus_amount=v.referral_bonus)
    db.add(r)
    db.flush()
    if note:
        rc.add_message(db, a, f"Referral note from {emp.name}: {note.strip()[:500]}", "system", application=app)
    from app.services.audit_service import log_action
    log_action(db, "referral_made", performed_by=emp.id, resource_type="referral", resource_id=r.id,
               details={"vacancy": v.code, "applicant_id": a.id, "new_person": made})
    return r


def _app(db: Session, r: Referral) -> Application | None:
    return (db.query(Application).execution_options(skip_scope=True).filter(Application.id == r.application_id)
            .first()) if r.application_id else None


def word(db: Session, r: Referral) -> str:
    if r.status in STATUS_WORDS:
        return STATUS_WORDS[r.status]
    app = _app(db, r)
    return STAGE_WORDS.get(app.stage, "Received") if app else "Received"


def mine(db: Session, emp: Employee) -> list[dict]:
    """The referrer's view: who, which job, where it stands in words; never the screening."""
    out = []
    for r in (db.query(Referral).execution_options(skip_scope=True).filter(Referral.referrer_id == emp.id)
              .order_by(Referral.id.desc())):
        v = db.query(Vacancy).execution_options(skip_scope=True).filter(Vacancy.id == r.vacancy_id).first()
        from app.models.recruit import Applicant
        a = db.query(Applicant).execution_options(skip_scope=True).filter(Applicant.id == r.applicant_id).first()
        out.append({"id": r.id, "name": a.name if a else None, "job": v.title if v else None,
                    "code": v.code if v else None, "where": word(db, r), "status": r.status,
                    "bonus_amount": r.bonus_amount, "currency": v.currency if v else None,
                    "bonus_due_on": r.bonus_due_on.isoformat() if r.bonus_due_on else None,
                    "created_at": r.created_at.isoformat()})
    return out


def hr_view(db: Session, r: Referral) -> dict:
    app = _app(db, r)
    v = db.get(Vacancy, r.vacancy_id)
    ref = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == r.referrer_id).first()
    from app.models.recruit import Applicant
    a = db.get(Applicant, r.applicant_id)
    return {"id": r.id, "status": r.status, "where": word(db, r), "stage": app.stage if app else None,
            "application_id": r.application_id, "applicant_id": r.applicant_id, "name": a.name if a else None,
            "vacancy_id": r.vacancy_id, "code": v.code if v else None, "job": v.title if v else None,
            "referrer_id": r.referrer_id, "referrer": ref.name if ref else None, "note": r.note,
            "bonus_amount": r.bonus_amount, "currency": v.currency if v else None,
            "bonus_due_on": r.bonus_due_on.isoformat() if r.bonus_due_on else None, "pay_input_id": r.pay_input_id, "created_at": r.created_at.isoformat()}


def hr_list(db: Session, status: str | None = None, vacancy_id: int | None = None) -> list[dict]:
    q = db.query(Referral)
    if status:
        q = q.filter(Referral.status == status)
    if vacancy_id:
        q = q.filter(Referral.vacancy_id == vacancy_id)
    return [hr_view(db, r) for r in q.order_by(Referral.id.desc()).limit(1000)]


def close(db: Session, r: Referral, by: Employee) -> Referral:
    if r.status == "bonus_paid":
        raise HTTPException(409, "The bonus is already paid")
    if r.status == "bonus_due" and r.pay_input_id:
        _drop_input(db, r)
    r.status = "closed"
    from app.services.audit_service import log_action
    log_action(db, "referral_closed", performed_by=by.id, resource_type="referral", resource_id=r.id, details={})
    return r


def _drop_input(db: Session, r: Referral) -> None:
    from app.models.pay_inputs import PayInput
    from app.services.monthly_inputs import final_record
    pi = db.get(PayInput, r.pay_input_id)
    if pi is None:
        return
    if final_record(db, pi.employee_id, pi.year, pi.month) is not None:
        raise HTTPException(409, "The bonus is in a final payroll month: it can't be taken back here")
    db.delete(pi)
    r.pay_input_id = None


# ─────────────────────────────────────────────── Day 1 and the bonus

def on_joined(db: Session, c, emp: Employee) -> int:
    """Called on Day 1 for the Candidate made from an application: its referral is joined, bonus due later."""
    wait = int(rc.settings_of(db)["referral_wait_days"])
    joined = c.joining_date or date.today()
    n = 0
    apps = db.query(Application).execution_options(skip_scope=True).filter(Application.candidate_id == c.id).all()
    for app in apps:
        for r in (db.query(Referral).execution_options(skip_scope=True)
                  .filter(Referral.application_id == app.id, Referral.status.in_(("submitted", "in_process")))):
            r.status, r.bonus_due_on = "joined", joined + timedelta(days=wait)
            if r.bonus_amount is None:
                r.bonus_amount = app.vacancy.referral_bonus if app.vacancy else None
            n += 1
        rc.add_message(db, app.applicant, f"Joined as employee {emp.employee_code or emp.id} on {joined:%d %b %Y}",
                       "system", application=app)
    db.commit()
    return n


def _next_open_month(db: Session, employee_id: int, start: date) -> tuple[int, int]:
    from app.services.monthly_inputs import final_record
    y, m = start.year, start.month
    for _ in range(24):
        if final_record(db, employee_id, y, m) is None:
            return y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return y, m


def run_due(db: Session, today: date | None = None) -> dict:
    from app.models.pay_inputs import PayInput
    from app.models.candidate import Candidate
    from app.services.audit_service import log_action
    from app.services.monthly_inputs import final_record
    today = today or date.today()
    out = {"added": 0, "closed": 0, "paid": 0}
    due = (db.query(Referral).execution_options(skip_scope=True)
           .filter(Referral.status == "joined", Referral.bonus_due_on.isnot(None), Referral.bonus_due_on <= today))
    for r in due.all():
        app = _app(db, r)
        cand = (db.query(Candidate).execution_options(skip_scope=True).filter(Candidate.id == app.candidate_id)
                .first()) if app and app.candidate_id else None
        joiner = (db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == cand.employee_id)
                  .first()) if cand and cand.employee_id else None
        referrer = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == r.referrer_id).first()
        if joiner is None or not joiner.is_active or referrer is None or not referrer.is_active or not r.bonus_amount:
            r.status = "closed"
            log_action(db, "referral_closed", performed_by=None, resource_type="referral", resource_id=r.id,
                       details={"why": "joiner left" if joiner is None or not joiner.is_active else
                                ("referrer left" if referrer is None or not referrer.is_active else "no bonus")})
            out["closed"] += 1
            continue
        y, m = _next_open_month(db, referrer.id, max(today, r.bonus_due_on))
        a_name = app.applicant.name if app and app.applicant else "a referral"
        pi = PayInput(employee_id=referrer.id, year=y, month=m, kind="bonus", label="Referral bonus",
                      amount=round(float(r.bonus_amount), 2), note=f"Referral: {a_name} joined"[:300],
                      source="referral")
        db.add(pi)
        db.flush()
        r.pay_input_id, r.status = pi.id, "bonus_due"
        log_action(db, "referral_bonus_added", performed_by=None, resource_type="referral", resource_id=r.id,
                   details={"pay_input_id": pi.id, "year": y, "month": m, "amount": pi.amount})
        out["added"] += 1
    for r in (db.query(Referral).execution_options(skip_scope=True)
              .filter(Referral.status == "bonus_due", Referral.pay_input_id.isnot(None)).all()):
        pi = db.get(PayInput, r.pay_input_id)
        if pi is not None and final_record(db, pi.employee_id, pi.year, pi.month) is not None:
            r.status = "bonus_paid"
            out["paid"] += 1
    db.commit()
    return out
