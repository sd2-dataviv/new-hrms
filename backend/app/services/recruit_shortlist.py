"""
§70 (gap analysis phase 4, REC-05/06): HR's phone pre-screen, screened applicants sent to the hiring manager, the
manager's decision and the shortlist SLA.

  prescreen(db, user, app, outcome, notes)    HR's record of the phone call
  send_to_manager(db, user, v, ids, note)     one ShortlistRequest per applicant, due in N working days at the site
  open_for(db, user, vacancy_id)              what waits for this person (the hiring manager or their delegate), or HR
  decide(db, user, request_id, ...)           Shortlist / Not Suitable (a coded reason); never tells the candidate
  run_sla(db, now)                            the morning after the due day: the manager (and delegate); a working
                                              day later: the recruiter and this company's HR (from workflow.run_sla)
  sla_report(db, since)                       decided on time / late / waiting, per manager
  inbox_items(db, user)                       adverts to approve and shortlists to return (links only)

A request is open while decision is null and the application is still in HR review; any other stage change closes
it (recruit_core.move), and so does erasing the applicant.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.employee import Employee
from app.models.recruit import (OPEN_STAGES, PRESCREEN_OUTCOMES, Applicant, ApplicantFile, Application,
                                ShortlistRequest, Vacancy)
from app.services import recruit_core as rc
from app.services.audit_service import log_action
from app.services.recruit_vacancies import _names, err, is_hr, iso, task_link, tell_acting_managers

SENDABLE = ("applied", "screening", "hr_review", "on_hold")
MAX_SEND = 200
REMIND_HOUR = 9                                           # reminders go from 09:00 at the site


def _tz(db: Session, v: Vacancy) -> ZoneInfo:
    from app.services.recruit_interviews import vacancy_tz
    return ZoneInfo(vacancy_tz(db, v))


def local_now(db: Session, v: Vacancy, now: datetime | None = None) -> datetime:
    now = now or datetime.utcnow()
    return now.replace(tzinfo=ZoneInfo("UTC")).astimezone(_tz(db, v))


def prescreen(db: Session, user: Employee, app: Application, outcome: str, notes: str | None) -> Application:
    if app.stage not in OPEN_STAGES:
        raise HTTPException(409, f"This application is {app.stage}")
    if app.applicant.erased_at:
        raise HTTPException(409, "This applicant's data was deleted")
    if outcome not in PRESCREEN_OUTCOMES:
        raise err("outcome", "Pass, fail or hold")
    app.prescreen = {"by": user.id, "by_name": user.name, "at": iso(datetime.utcnow()), "outcome": outcome,
                     "notes": (notes or "").strip()[:2000] or None}
    log_action(db, "application_prescreened", user.id, {"outcome": outcome}, resource_type="application",
               resource_id=app.id)
    db.commit()
    return app


def _open(db: Session, app_id: int) -> ShortlistRequest | None:
    return (db.query(ShortlistRequest).execution_options(skip_scope=True)
            .filter(ShortlistRequest.application_id == app_id, ShortlistRequest.decision.is_(None)).first())


def send_to_manager(db: Session, user: Employee, v: Vacancy, application_ids: list[int], note: str | None) -> dict:
    if not v.hiring_manager_id:
        raise AppError(409, "Choose the hiring manager first: they shortlist", code="no_hiring_manager")
    mgr = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == v.hiring_manager_id).first()
    if mgr is None or not mgr.is_active:
        raise AppError(409, "The hiring manager has left: choose another one first", code="no_hiring_manager")
    ids = list(dict.fromkeys(int(i) for i in application_ids))[:MAX_SEND]
    if not ids:
        raise err("application_ids", "Choose the applicants to send")
    due = rc.working_days_after(db, v.entity_id, v.location_id, local_now(db, v).date(),
                                rc.settings_of(db)["shortlist_sla_days"])
    rows = {a.id: a for a in db.query(Application).filter(Application.id.in_(ids), Application.vacancy_id == v.id)}
    note = " ".join((note or "").split())[:500] or None
    sent, skipped = [], []
    for i in ids:
        app = rows.get(i)
        why = ("not an application for this job" if app is None
               else "deleted" if app.applicant.erased_at
               else f"already {app.stage}" if app.stage not in SENDABLE
               else "already with the manager" if _open(db, app.id) is not None else None)
        if why:
            skipped.append({"id": i, "why": why})
            continue
        if app.stage != "hr_review":
            rc.move(db, app, "hr_review", by=user.id)
        db.add(ShortlistRequest(application_id=app.id, vacancy_id=v.id, entity_id=v.entity_id,
                                manager_id=v.hiring_manager_id, sent_by=user.id, note=note, due_on=due))
        sent.append(app)
    if sent:
        log_action(db, "shortlist_sent", user.id, {"code": v.code, "applications": [a.id for a in sent],
                                                   "manager": v.hiring_manager_id, "due_on": due.isoformat()},
                   resource_type="vacancy", resource_id=v.id)
    db.commit()
    if sent:
        n = len(sent)
        tell_acting_managers(db, v.hiring_manager_id, f"Shortlist for {v.title}: {n} applicant{'s' if n != 1 else ''}",
                             f"{user.name} sent {n} applicant{'s' if n != 1 else ''} for {v.title} ({v.code}). "
                             f"Please decide by {due:%d %b}." + (f" Note: {note}" if note else ""), by=user.id)
    return {"sent": len(sent), "due_on": due.isoformat(), "skipped": skipped}


def _answers(app: Application) -> list[dict]:
    qs = {q.get("id"): q.get("text") for q in (app.vacancy.questions or [])}
    return [{"question": qs.get(k) or k, "answer": val} for k, val in (app.answers or {}).items()]


def request_view(db: Session, r: ShortlistRequest, names: dict | None = None, today: date | None = None,
                 user: Employee | None = None) -> dict:
    from app.services.recruit_applicants import is_acting_manager
    app = r.application
    a, v = app.applicant, app.vacancy
    names = names if names is not None else _names(db, [r.sent_by, r.decided_by, r.manager_id])
    today = today or date.today()
    files = [{"id": f.id, "kind": f.kind, "filename": f.filename, "mime": f.mime} for f in a.files if f.kind != "regret"]
    return {"id": r.id, "application_id": app.id, "vacancy": {"id": v.id, "code": v.code, "title": v.title},
            "applicant": {"id": a.id, "name": a.name, "city": a.city, "experience_years": a.experience_years,
                          "current_employer": a.current_employer, "skills": a.skills or [],
                          "notice_days": a.notice_days, "expected_pay": app.expected_pay or a.expected_pay,
                          "currency": v.currency},
            "score": app.score, "screening": app.screening, "summary": app.summary, "answers": _answers(app),
            "prescreen": app.prescreen, "files": files, "stage": app.stage,
            "sent_by": r.sent_by, "sent_by_name": names.get(r.sent_by), "sent_at": iso(r.sent_at), "note": r.note,
            "due_on": r.due_on.isoformat(), "overdue": r.decision is None and today > r.due_on,
            "manager_id": r.manager_id, "manager_name": names.get(r.manager_id),
            "decision": r.decision, "decided_by_name": names.get(r.decided_by), "decided_at": iso(r.decided_at),
            "reason_code": r.reason_code, "decision_note": r.decision_note,
            "can_decide": (user is not None and r.decision is None and app.stage == "hr_review"
                           and is_acting_manager(db, user, v))}


def _open_query(db: Session, scoped: bool = False):
    """Open requests. scoped: an HR person sees only their companies' (the scheduler and managers: every company)."""
    q = db.query(ShortlistRequest)
    return ((q if scoped else q.execution_options(skip_scope=True))
            .join(Application, Application.id == ShortlistRequest.application_id)
            .join(Applicant, Applicant.id == Application.applicant_id)
            .filter(ShortlistRequest.decision.is_(None), Application.stage == "hr_review",
                    Applicant.erased_at.is_(None)))


def adverts_waiting(db: Session, user: Employee) -> list[dict]:
    from app.services import recruit_channels
    from app.services.recruit_applicants import acting_manager_ids
    rows = (db.query(Vacancy).execution_options(skip_scope=True)
            .filter(Vacancy.advert_status == "waiting", Vacancy.hiring_manager_id.in_(acting_manager_ids(db, user)))
            .order_by(Vacancy.advert_asked_at).limit(100).all())
    out = []
    for v in rows:
        job = recruit_channels.job_of(db, v)
        out.append({"id": v.id, "code": v.code, "title": v.title, "asked_at": iso(v.advert_asked_at),
                    "site": job.get("site"), "employment_type": v.employment_type, "openings": v.openings,
                    "description": v.description, "pay": job["texts"]["en"].get("pay"),
                    "experience_min": v.experience_min, "education": v.education, "closes_on": job.get("closes_on"),
                    "questions": [q.get("text") for q in v.questions or []]})
    return out


def open_for(db: Session, user: Employee, vacancy_id: int | None = None) -> dict:
    """The person's shortlist queue (HR: every open request) and the adverts waiting for them."""
    from app.services.recruit_applicants import acting_manager_ids
    q = _open_query(db, scoped=is_hr(user))
    if vacancy_id:
        q = q.filter(ShortlistRequest.vacancy_id == vacancy_id)
    if not is_hr(user):
        q = q.join(Vacancy, Vacancy.id == ShortlistRequest.vacancy_id).filter(
            Vacancy.hiring_manager_id.in_(acting_manager_ids(db, user)))
    rows = q.order_by(ShortlistRequest.due_on, ShortlistRequest.id).limit(500).all()
    names = _names(db, [i for r in rows for i in (r.sent_by, r.manager_id)])
    return {"requests": [request_view(db, r, names, user=user) for r in rows], "adverts": adverts_waiting(db, user)}


def _request_for(db: Session, user: Employee, request_id: int, lock: bool = False) -> ShortlistRequest:
    from app.services.recruit_applicants import is_acting_manager
    q = db.query(ShortlistRequest).execution_options(skip_scope=True).filter(ShortlistRequest.id == request_id)
    r = (q.with_for_update().populate_existing() if lock else q).first()
    if r is None:
        raise HTTPException(404, "Not found")
    if is_acting_manager(db, user, r.application.vacancy):
        return r
    from app.services import org_scope
    seen = org_scope.visible_entity_ids(db)
    if not is_hr(user) or (seen is not None and r.entity_id not in seen):
        raise HTTPException(404, "Not found")
    return r


def decide(db: Session, user: Employee, request_id: int, decision: str, reason_code: str | None = None,
           note: str | None = None) -> ShortlistRequest:
    from app.services.recruit_applicants import is_acting_manager
    r = _request_for(db, user, request_id, lock=True)
    app, v = r.application, r.application.vacancy
    if not is_acting_manager(db, user, v):
        raise HTTPException(404, "Not found")                 # HR moves the applicant itself; the request then closes
    if r.decision is not None or app.stage != "hr_review" or app.applicant.erased_at:
        raise HTTPException(409, "This applicant is no longer waiting for your decision")
    if decision not in ("shortlist", "reject"):
        raise err("decision", "Shortlist or reject")
    note = " ".join((note or "").split())[:500] or None
    code = rc.check_reason(db, reason_code, note) if decision == "reject" else None
    r.decision, r.decided_by, r.decided_at = decision, user.id, datetime.utcnow()
    r.reason_code, r.decision_note = code, note
    rc.move(db, app, "shortlisted" if decision == "shortlist" else "rejected", by=user.id,
            reason=note or (None if decision == "shortlist" else f"Not shortlisted by {user.name}"), reason_code=code)
    if decision == "reject":
        rc.set_retention(db, app.applicant)
    log_action(db, "shortlist_decided", user.id, {"decision": decision, "reason_code": code, "code": v.code,
                                                  "for": v.hiring_manager_id if v.hiring_manager_id != user.id
                                                  else None}, resource_type="application", resource_id=app.id)
    db.commit()
    left = _open_query(db).filter(ShortlistRequest.vacancy_id == v.id).count()
    if not left:                                               # the batch is done: HR is told once
        _tell_done(db, user, v)
    return r


def _tell_done(db: Session, user: Employee, v: Vacancy) -> None:
    from app.services import notification_service
    since = datetime.utcnow() - timedelta(days=30)
    done = (db.query(ShortlistRequest.decision).execution_options(skip_scope=True)
            .filter(ShortlistRequest.vacancy_id == v.id, ShortlistRequest.decided_by == user.id,
                    ShortlistRequest.decided_at >= since).all())
    yes = sum(1 for (d,) in done if d == "shortlist")
    no = sum(1 for (d,) in done if d == "reject")
    for pid in {v.recruiter_id or v.created_by} - {None, user.id}:
        notification_service.notify(db, pid, f"Shortlist returned: {v.title}",
                                    f"{user.name} decided on every applicant sent for {v.code}: {yes} shortlisted, "
                                    f"{no} not suitable.", category="hiring", link=f"/hiring/vacancies/{v.id}",
                                    created_by=user.id)


def file_for(db: Session, user: Employee, request_id: int, file_id: int) -> ApplicantFile:
    r = _request_for(db, user, request_id)
    f = (db.query(ApplicantFile).filter(ApplicantFile.id == file_id,
                                        ApplicantFile.applicant_id == r.application.applicant_id).first())
    if f is None or f.kind == "regret" or r.application.applicant.erased_at:
        raise HTTPException(404, "File not found")
    log_action(db, "applicant_file_opened", user.id, {"file": f.id, "via": "shortlist"}, resource_type="applicant",
               resource_id=r.application.applicant_id)
    db.commit()
    return f


# ─────────────────────────────────────────────── SLA

def run_sla(db: Session, now: datetime | None = None) -> dict:
    """Level 1 on the first working day after the due day, from 09:00 at the site: the manager and their delegates.
    Level 2 one working day later: the vacancy's recruiter and this company's HR. One message per person and job."""
    from app.models.workflow import ApprovalReminder
    from app.services import manpower, notification_service, workflow
    from app.services.attendance_status import is_off_day
    now = now or datetime.utcnow()
    done = {(r.item_id, r.level) for r in db.query(ApprovalReminder).filter(ApprovalReminder.kind == "shortlist")}
    groups: dict[tuple, list] = {}
    for r in _open_query(db).all():
        if (r.id, 2) in done:
            continue
        v = r.application.vacancy
        local = local_now(db, v, now)
        today = local.date()
        if local.hour < REMIND_HOUR or is_off_day(db, today, v.entity_id, v.location_id):
            continue
        first = rc.working_days_after(db, v.entity_id, v.location_id, r.due_on, 1)
        second = rc.working_days_after(db, v.entity_id, v.location_id, r.due_on, 2)
        for level, day in ((1, first), (2, second)):
            if today >= day and (r.id, level) not in done:
                groups.setdefault((level, v.id), []).append(r)
    sent = {"shortlist_reminders": 0, "shortlist_escalations": 0}
    for (level, vid), rows in groups.items():
        v = rows[0].application.vacancy
        names = ", ".join(r.application.applicant.name for r in rows[:10]) + (" …" if len(rows) > 10 else "")
        n, due = len(rows), min(r.due_on for r in rows)
        manager = _names(db, [v.hiring_manager_id]).get(v.hiring_manager_id) or "The hiring manager"
        if level == 1:
            people = {v.hiring_manager_id, *workflow.delegates_of(db, v.hiring_manager_id, now.date())} - {None}
            for pid in people:
                e = db.get(Employee, pid)
                if e is not None and e.is_active:
                    notification_service.notify(db, pid, f"Shortlist overdue: {v.title}",
                                                f"{n} applicant{'s' if n != 1 else ''} for {v.code} were due on "
                                                f"{due:%d %b}: {names}.", category="hiring", link=task_link(e),
                                                commit=False)
        else:
            people = ({v.recruiter_id} | manpower.eligible_ids(db, {"who": "hr"}, v.entity_id)) - {None,
                                                                                                 v.hiring_manager_id}
            for pid in people:
                notification_service.notify(db, pid, f"Manager's shortlist overdue: {v.title}",
                                            f"{manager} has not decided on {n} applicant{'s' if n != 1 else ''} for "
                                            f"{v.code} (due {due:%d %b}): {names}.", category="hiring",
                                            link=f"/hiring/vacancies/{v.id}", commit=False)
        for r in rows:
            db.add(ApprovalReminder(kind="shortlist", item_id=r.id, level=level, sent_at=now))
        log_action(db, "shortlist_reminded" if level == 1 else "shortlist_escalated", None,
                   {"code": v.code, "requests": [r.id for r in rows], "to": sorted(people)}, resource_type="vacancy",
                   resource_id=v.id)
        sent["shortlist_reminders" if level == 1 else "shortlist_escalations"] += 1
    db.commit()
    return sent


def sla_report(db: Session, since: date | None = None) -> list[dict]:
    """Per manager: requests decided on time (on or before the due day), late, and still waiting."""
    since = since or (date.today() - timedelta(days=90))
    rows = (db.query(ShortlistRequest).filter(ShortlistRequest.sent_at >= datetime.combine(since, datetime.min.time()),
                                              ShortlistRequest.decision.in_(("shortlist", "reject"))
                                              | ShortlistRequest.decision.is_(None)).all())
    out: dict[int, dict] = {}
    today = date.today()
    for r in rows:
        m = out.setdefault(r.manager_id or 0, {"manager_id": r.manager_id, "on_time": 0, "late": 0, "waiting": 0,
                                                "overdue": 0})
        if r.decision is None:
            m["waiting"] += 1
            m["overdue"] += int(today > r.due_on)
        elif r.decided_at.date() <= r.due_on:
            m["on_time"] += 1
        else:
            m["late"] += 1
    names = _names(db, [m["manager_id"] for m in out.values()])
    for m in out.values():
        m["manager_name"] = names.get(m["manager_id"]) or "—"
        decided = m["on_time"] + m["late"]
        m["on_time_pct"] = round(100 * m["on_time"] / decided) if decided else None
    return sorted(out.values(), key=lambda m: m["manager_name"])


# ─────────────────────────────────────────────── inbox

def inbox_items(db: Session, user: Employee) -> list[dict]:
    """The hiring manager's (or delegate's) tasks, as links: the decision needs a reason, so no inline actions."""
    from app.services.inbox import _iso, _overdue
    from app.services.recruit_applicants import acting_manager_ids
    acting = acting_manager_ids(db, user)
    out, link = [], task_link(user)
    for v in (db.query(Vacancy).execution_options(skip_scope=True)
              .filter(Vacancy.advert_status == "waiting", Vacancy.hiring_manager_id.in_(acting)).limit(100)):
        out.append({"kind": "advert", "id": v.id, "title": f"Approve the advert: {v.title} ({v.code})",
                    "subtitle": "Approve it or ask for changes before it is published", "employee": None,
                    "created_at": _iso(v.advert_asked_at), "overdue": _overdue(v.advert_asked_at), "link": link,
                    "actions": []})
    rows = (_open_query(db).join(Vacancy, Vacancy.id == ShortlistRequest.vacancy_id)
            .filter(Vacancy.hiring_manager_id.in_(acting)).all())
    by_vacancy: dict[int, list] = {}
    for r in rows:
        by_vacancy.setdefault(r.vacancy_id, []).append(r)
    today = date.today()
    for vid, rs in by_vacancy.items():
        v, due = rs[0].application.vacancy, min(r.due_on for r in rs)
        n = len(rs)
        out.append({"kind": "shortlist", "id": vid, "title": f"Shortlist {n} applicant{'s' if n != 1 else ''}: "
                                                            f"{v.title} ({v.code})",
                    "subtitle": f"Due {due:%d %b}" + (" · overdue" if today > due else ""), "employee": None,
                    "created_at": _iso(min(r.sent_at for r in rs)), "overdue": today > due, "link": link,
                    "actions": []})
    return out
