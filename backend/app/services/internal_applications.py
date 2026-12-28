"""
§77 (§66 phase 11): an employee applies for an open internal job themselves (ADR 0016).

  apply(db, emp, vacancy_id, note, resume)   an active employee not on notice; one application per job; the applicant
                                             record names the employee (`internal_employee_id`), channel "internal";
                                             the recruiter is told, the employee's manager only if Hiring Settings say so
  mine(db, emp)                              their internal applications, in stage words (as referrals show them)
  withdraw(db, emp, application_id)          before a decision
  internal_view(db, a)                       what HR sees beside the application: current job, department, manager
"""
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.employee import Employee
from app.models.recruit import Applicant, Application, Vacancy
from app.services import recruit_channels as ch
from app.services import recruit_core as rc
from app.services.audit_service import log_action

CLOSED = ("selected", "rejected", "withdrawn")


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _on_notice(db: Session, emp: Employee) -> bool:
    from app.models.exit import OPEN, ExitCase
    return db.query(ExitCase.id).filter(ExitCase.employee_id == emp.id, ExitCase.status.in_(OPEN)).first() is not None


def apply(db: Session, emp: Employee, vacancy_id: int, note: str | None = None,
          resume: tuple[str, bytes, str | None] | None = None) -> dict:
    from app.services import notification_service
    v = db.query(Vacancy).execution_options(skip_scope=True).filter(Vacancy.id == vacancy_id).first()
    if v is None or not ch.is_open(v):
        raise _err("vacancy_id", "This job is not open")
    if not emp.is_active:
        raise HTTPException(403, "Only current employees apply for internal jobs")
    if _on_notice(db, emp):
        raise AppError(409, "You are leaving: internal jobs are for people staying on", code="on_notice")
    if not emp.phone and not emp.email:
        raise AppError(409, "Add a phone number or e-mail to your profile first", code="no_contact")
    if resume:
        ch.validate_resume(resume[0], resume[1])
    a = (db.query(Applicant).execution_options(skip_scope=True)
         .filter(Applicant.entity_id == v.entity_id, Applicant.internal_employee_id == emp.id).first())
    if a is None:
        a, _ = rc.upsert_applicant(db, v.entity_id, name=emp.name, phone=emp.phone, email=emp.email,
                                   language=emp.language or "en", source="internal", consent=True,
                                   source_detail=f"Employee {emp.employee_code or emp.id}"[:150], by=emp.id,
                                   current_employer="(this company)")
        a.internal_employee_id = emp.id
    if (db.query(Application.id).execution_options(skip_scope=True)
            .filter(Application.vacancy_id == v.id, Application.applicant_id == a.id).first()):
        raise AppError(409, "You have already applied for this job", code="already_applied")
    if resume:
        ch.store_resume(db, a, resume[0], resume[1], resume[2])
    app, _ = rc.apply(db, a, v, source="internal", by=emp.id)
    note = (note or "").strip()[:500]
    if note:
        rc.add_message(db, a, f"Note from the employee: {note}", "system", application=app)
    log_action(db, "internal_application_made", emp.id, {"vacancy": v.code, "application_id": app.id},
               resource_type="application", resource_id=app.id)
    db.commit()
    tell = {v.recruiter_id} - {None, emp.id}
    for pid in tell:
        notification_service.notify(db, pid, f"Internal application: {v.title}",
                                    f"{emp.name} ({emp.designation or 'employee'}) applied from inside the company.",
                                    category="hiring", link=f"/hiring/applications/{app.id}", created_by=emp.id)
    if rc.settings_of(db).get("internal_tell_manager") and emp.reporting_manager_id \
            and emp.reporting_manager_id not in tell:
        notification_service.notify(db, emp.reporting_manager_id, f"{emp.name} applied for an internal job",
                                    f"{v.title} ({v.code}).", category="hiring", created_by=emp.id)
    return next(x for x in mine(db, emp) if x["id"] == app.id)


def mine(db: Session, emp: Employee) -> list[dict]:
    from app.services.referrals import STAGE_WORDS
    ids = [i for (i,) in db.query(Applicant.id).execution_options(skip_scope=True)
           .filter(Applicant.internal_employee_id == emp.id)]
    rows = (db.query(Application, Vacancy).execution_options(skip_scope=True)
            .join(Vacancy, Vacancy.id == Application.vacancy_id)
            .filter(Application.applicant_id.in_(ids or [-1])).order_by(Application.id.desc()).all())
    return [{"id": app.id, "vacancy_id": v.id, "title": v.title, "code": v.code,
             "stage": STAGE_WORDS.get(app.stage, "Being reviewed"), "closed": app.stage in CLOSED,
             "applied_at": app.created_at.isoformat(timespec="seconds") if app.created_at else None}
            for app, v in rows]


def withdraw(db: Session, emp: Employee, application_id: int) -> dict:
    app = db.query(Application).execution_options(skip_scope=True).filter(Application.id == application_id).first()
    a = db.get(Applicant, app.applicant_id) if app is not None else None
    if a is None or a.internal_employee_id != emp.id:
        raise HTTPException(404, "Application not found")
    if app.stage in CLOSED:
        raise AppError(409, "This application is already closed", code="application_closed")
    rc.move(db, app, "withdrawn", by=emp.id, reason="Withdrawn by the employee")
    log_action(db, "internal_application_withdrawn", emp.id, {"application_id": app.id},
               resource_type="application", resource_id=app.id)
    db.commit()
    return next(x for x in mine(db, emp) if x["id"] == app.id)


def internal_view(db: Session, a: Applicant) -> dict | None:
    if not a.internal_employee_id:
        return None
    e = db.get(Employee, a.internal_employee_id)
    if e is None:
        return None
    m = db.get(Employee, e.reporting_manager_id) if e.reporting_manager_id else None
    return {"employee_id": e.id, "name": e.name, "designation": e.designation, "department": e.department,
            "manager": m.name if m else None, "active": bool(e.is_active)}
