"""Phase 12: probation and confirmation.

start(emp)          on Day 1 (services/hiring) or by HR: the end date from the policy, a
                    check-in on each check-in day that falls before the end, and the
                    decision, due decision_lead_days before the end.
submit_checkin      the manager (or HR when there is none) rates 1-5 and comments; the
                    attendance summary from the punches is kept with it.
recommend           on the decision: confirm / extend (with the days, within the policy's
                    longest extension) / not confirmed, with a reason. HR approves it in the
                    Inbox (or sends it back); HR recommending approves at once.
approve             confirm: status confirmed, the confirmation letter (signed by HR, sent to
                    the employee), employee.confirmed. extend: the new end, a check-in half
                    way, a new decision, the extension letter. not confirmed: status notice,
                    HR is asked to start the exit (Phase 13).
run_daily           due-day reminders, escalation once overdue (the manager's manager and
                    HR), and the plan for people put on probation by the migration.

The employee sees the outcome and their letters, never ratings or comments.
"""
import logging
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.probation import (COUNTRY_DEFAULTS, DEFAULT_CHECKINS, OUTCOMES, RATING_KEYS,
                                  ProbationDecision, ProbationPolicy, ProbationReview)

log = logging.getLogger(__name__)
LETTERS = {"confirm": "confirmation_letter", "extend": "probation_extension_letter"}


def _err(field: str, msg: str):
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


# ─────────────────────────────────────────────────────────────── the policy

def entity_of(db: Session, emp: Employee):
    from app.services import org_scope
    return org_scope.entity_of(db, emp)


def policy_for(db: Session, emp: Employee) -> ProbationPolicy:
    """The entity's policy for this employment type, else its general one, else a default
    from the entity's country (not saved)."""
    ent = entity_of(db, emp)
    eid = ent.id if ent else None
    rows = (db.query(ProbationPolicy).filter(ProbationPolicy.is_active == True,  # noqa: E712
                                             ProbationPolicy.entity_id.in_([eid, None] if eid else [None])).all())
    for test in (lambda p: p.entity_id == eid and p.employment_type == emp.employment_type,
                 lambda p: p.entity_id == eid and p.employment_type is None,
                 lambda p: p.entity_id is None and p.employment_type in (emp.employment_type, None)):
        hit = next((p for p in rows if test(p)), None)
        if hit is not None:
            return hit
    length, ext, notice = COUNTRY_DEFAULTS.get((ent.country if ent else "IN") or "IN", (180, 90, 15))
    return ProbationPolicy(entity_id=eid, length_days=length, checkin_days=list(DEFAULT_CHECKINS),
                           max_extension_days=ext, notice_days=notice, decision_lead_days=7)


def policy_view(p: ProbationPolicy, entity=None) -> dict:
    return {"id": p.id, "entity_id": p.entity_id, "entity": entity.name if entity else None,
            "country": entity.country if entity else None, "employment_type": p.employment_type,
            "length_days": p.length_days, "checkin_days": list(p.checkin_days or []),
            "max_extension_days": p.max_extension_days, "notice_days": p.notice_days,
            "decision_lead_days": p.decision_lead_days, "early_reminder_days": int(p.early_reminder_days or 0),
            "leave_after_confirmation": p.leave_after_confirmation,
            "loans_after_confirmation": p.loans_after_confirmation, "is_active": p.is_active}


# ─────────────────────────────────────────────────────────────── the plan

def _start_of(emp: Employee) -> date:
    j = emp.join_date
    return (j.date() if isinstance(j, datetime) else j) if j else date.today()


MIN_AFTER_INTERNSHIP = 30


def start(db: Session, emp: Employee, start_day: date | None = None, commit: bool = True,
          shorten_days: int = 0) -> list[ProbationReview]:
    """Put them on probation from start_day (their joining day by default) and make the plan.
    shorten_days: a converted intern's probation is shorter by their internship (at least 30 days)."""
    if emp.employment_status == "probation" and _open(db, emp):
        raise HTTPException(409, f"{emp.name} is already on probation until {emp.probation_end:%d %b %Y}")
    if not emp.is_active:
        raise HTTPException(409, f"{emp.name} is not active")
    if start_day is not None and emp.join_date and start_day < _start_of(emp):
        raise _err("start_date", f"On or after their joining day ({_start_of(emp):%d %b %Y})")
    p = policy_for(db, emp)
    begin = start_day or _start_of(emp)
    length = p.length_days if not shorten_days else max(MIN_AFTER_INTERNSHIP, p.length_days - shorten_days)
    if begin + timedelta(days=length) < date.today():
        raise HTTPException(422, f"That probation would already have ended on {begin + timedelta(days=length):%d %b %Y}")
    emp.employment_status = "probation"
    emp.probation_end = begin + timedelta(days=length)
    emp.confirmed_on = None
    emp.probation_extended_days = 0
    rows = _plan(db, emp, p, begin)
    if commit:
        db.commit()
    return rows


def start_for_new_hire(db: Session, emp: Employee, commit: bool = True) -> None:
    """HR adding someone by the form: probation from their joining day (interns: none; already over: none)."""
    from app.services import internship
    if emp.employment_type == "intern" or internship.current(db, emp.id) is not None:
        return None
    if _start_of(emp) + timedelta(days=policy_for(db, emp).length_days) < date.today():
        return None
    start(db, emp, commit=commit)
    return None


def _open(db: Session, emp: Employee) -> list[ProbationReview]:
    return db.query(ProbationReview).filter(ProbationReview.employee_id == emp.id, ProbationReview.status == "open").all()


def _plan(db: Session, emp: Employee, p: ProbationPolicy, begin: date, today: date | None = None) -> list[ProbationReview]:
    """The check-ins and the decision. Nothing is made already late: when the probation is
    set up after its start (HR starting it for someone who joined weeks ago, or the
    migration), the past check-ins are dropped except the latest one, which is due today
    (unless the decision is due by then); a decision whose day has passed is due today."""
    today = today or date.today()
    end = emp.probation_end
    decision_due = max(today, begin + timedelta(days=1), end - timedelta(days=p.decision_lead_days or 0))
    days = sorted({int(x) for x in (p.checkin_days or []) if int(x) > 0})
    rows, missed = [], None
    for n in days:
        due = begin + timedelta(days=n)
        if due >= decision_due:
            continue
        if due < today:
            missed = n                                        # the latest one already past
            continue
        rows.append(ProbationReview(employee_id=emp.id, kind="checkin", day_no=n, due_date=due))
    if missed is not None and today < decision_due and not any(r.due_date == today for r in rows):
        rows.insert(0, ProbationReview(employee_id=emp.id, kind="checkin", day_no=missed, due_date=today))
    rows.append(ProbationReview(employee_id=emp.id, kind="decision", due_date=decision_due))
    db.add_all(rows)
    db.flush()
    return rows


def ensure_plans(db: Session) -> int:
    """People on probation with nothing open (the migration put them there): make their plan."""
    made = 0
    on = db.query(Employee).filter(Employee.employment_status == "probation", Employee.is_active == True).all()  # noqa: E712
    for emp in on:
        if _open(db, emp) or db.query(ProbationDecision.id).filter(ProbationDecision.employee_id == emp.id,
                                                                   ProbationDecision.status == "pending_hr").first():
            continue
        p = policy_for(db, emp)
        if emp.probation_end is None:
            emp.probation_end = _start_of(emp) + timedelta(days=p.length_days)
        _plan(db, emp, p, _start_of(emp))
        made += 1
    db.commit()
    return made


# ─────────────────────────────────────────────────────────────── who may do what

SELF_DECISION = "Another HR person decides your probation"


def is_hr(user: Employee) -> bool:
    return user.role == "admin"


def may_review(db: Session, user: Employee, emp: Employee) -> bool:
    """HR, or the employee's manager (or the manager they stand in for)."""
    if is_hr(user):
        return True
    if user.id == emp.id:
        return False
    from app.core.dependencies import team_member_ids
    return emp.id in team_member_ids(user, db)


def _review(db: Session, rid: int, user: Employee) -> ProbationReview:
    r = db.get(ProbationReview, rid)
    if r is None or r.employee is None or not may_review(db, user, r.employee):
        raise HTTPException(404, "Check-in not found")
    return r


# ─────────────────────────────────────────────────────────────── check-ins

def attendance_summary(db: Session, emp: Employee, start_day: date, end_day: date) -> dict:
    """From the punches: days present, late, half, absent, on leave, and the average hours."""
    from app.services import attendance_status
    from app.services.payroll_service import worked_minutes_of
    end_day = min(end_day, date.today())
    if end_day < start_day:
        return {"from": start_day.isoformat(), "to": end_day.isoformat(), "present": 0, "late": 0, "half_day": 0,
                "absent": 0, "leave": 0, "avg_hours": None}
    counts = {"present": 0, "late": 0, "half_day": 0, "absent": 0, "leave": 0}
    minutes, worked = 0, 0
    for d, (st, row) in attendance_status.statuses_for_range(db, emp, start_day, end_day).items():
        if st.leave and st.status not in attendance_status.PUNCH_STATUSES:
            counts["leave"] += 1
        elif st.status in counts:
            counts[st.status] += 1
        if row is not None and st.status in attendance_status.PUNCH_STATUSES:
            m = worked_minutes_of(row)
            if m:
                minutes += m
                worked += 1
    return {"from": start_day.isoformat(), "to": end_day.isoformat(), **counts,
            "avg_hours": round(minutes / worked / 60, 1) if worked else None}


def submit_checkin(db: Session, rid: int, user: Employee, ratings: dict, comment: str | None,
                   answers: dict | None) -> ProbationReview:
    from app.services import custom_fields
    r = _review(db, rid, user)
    if r.kind != "checkin":
        raise HTTPException(409, "This is the decision, not a check-in")
    if r.status != "open":
        raise HTTPException(409, f"This check-in is already {r.status}")
    if r.employee_id == user.id:
        raise HTTPException(403, "Your manager or another HR person fills in your check-in")
    errs = []
    clean = {}
    for k in RATING_KEYS:
        v = (ratings or {}).get(k)
        if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 5:
            errs.append({"loc": ["body", "ratings", k], "msg": "Choose 1 to 5", "type": "value_error"})
        else:
            clean[k] = v
    if errs:
        raise HTTPException(422, errs)
    emp = r.employee
    r.answers = custom_fields.clean(db, answers or {}, {}, entity="probation_review", creating=True) or None
    r.ratings, r.comment = clean, ((comment or "").strip()[:1000] or None)
    begin = _start_of(emp)
    r.attendance = attendance_summary(db, emp, begin, r.due_date)
    r.status, r.submitted_by, r.submitted_at = "submitted", user.id, datetime.utcnow()
    db.commit()
    return r


# ─────────────────────────────────────────────────────────────── the decision

def recommend(db: Session, rid: int, user: Employee, outcome: str, reason: str | None,
              extend_days: int | None, request=None) -> ProbationDecision:
    r = _review(db, rid, user)
    emp = r.employee
    if r.kind != "decision":
        raise HTTPException(409, "Recommend on the decision, not on a check-in")
    if emp.id == user.id:
        raise HTTPException(403, SELF_DECISION)
    if r.status != "open":
        raise HTTPException(409, f"The decision is already {r.status}")
    if outcome not in OUTCOMES:
        raise _err("outcome", "Confirm, extend or not confirmed")
    reason = (reason or "").strip()
    if outcome in ("extend", "not_confirmed") and len(reason) < 5:
        raise _err("reason", "Say why (at least a few words)")
    p = policy_for(db, emp)
    new_end = None
    if outcome == "extend":
        room = max(0, (p.max_extension_days or 0) - (emp.probation_extended_days or 0))
        if room <= 0:
            raise _err("extend_days", "The probation can't be extended any more (the policy's longest extension "
                                      "is used up): confirm, or not confirmed")
        if not isinstance(extend_days, int) or not 1 <= extend_days <= room:
            raise _err("extend_days", f"1 to {room} days")
        new_end = emp.probation_end + timedelta(days=extend_days)
    d = ProbationDecision(employee_id=emp.id, review_id=r.id, outcome=outcome, reason=reason or None,
                          extend_days=extend_days if outcome == "extend" else None, old_end=emp.probation_end,
                          new_end=new_end, recommended_by=user.id)
    db.add(d)
    r.status, r.submitted_by, r.submitted_at = "submitted", user.id, datetime.utcnow()
    db.flush()
    if is_hr(user):                                         # HR's own recommendation needs no second step
        return approve(db, d.id, user, None, request)
    db.commit()
    from app.services.notification_service import notify
    from app.services import journeys
    for hid in journeys.hr_for(db, emp):
        if hid == user.id:
            continue
        notify(db, hid, title="Probation decision to approve",
               message=f"{user.name} recommends: {_label(outcome)} for {emp.name}.", category="task",
               link=f"/probation/employees/{emp.id}", commit=False)
    db.commit()
    return d


def _label(outcome: str) -> str:
    return {"confirm": "confirm", "extend": "extend the probation", "not_confirmed": "not confirm"}[outcome]


def approve(db: Session, did: int, hr: Employee, note: str | None, request=None) -> ProbationDecision:
    from app.services.audit_service import log_action
    from app.services.notification_service import notify
    d = db.get(ProbationDecision, did)
    if d is None:
        raise HTTPException(404, "Decision not found")
    if d.status != "pending_hr":
        raise HTTPException(409, f"This decision is already {d.status.replace('_', ' ')}")
    if d.employee_id == hr.id:
        raise HTTPException(403, SELF_DECISION)
    emp = d.employee
    p = policy_for(db, emp)
    today = date.today()
    d.status, d.decided_by, d.decided_at, d.hr_note = "approved", hr.id, datetime.utcnow(), ((note or "").strip()[:500] or None)
    if d.outcome == "confirm":
        for r in _open(db, emp):
            r.status = "cancelled"
        emp.employment_status, emp.confirmed_on = "confirmed", today
        if p.leave_after_confirmation:
            _grant_earned_leave(db, emp, today)
        text = f"Your probation is over: you are confirmed from {today:%d %b %Y}."
    elif d.outcome == "extend":
        if d.extend_days and (emp.probation_extended_days or 0) + d.extend_days > (p.max_extension_days or 0):
            raise _err("extend_days", "More than the policy's longest extension")
        emp.probation_end = d.new_end
        emp.probation_extended_days = (emp.probation_extended_days or 0) + (d.extend_days or 0)
        mid = (d.old_end or today) + timedelta(days=max(1, (d.extend_days or 2) // 2))
        due = max(today + timedelta(days=1), d.new_end - timedelta(days=p.decision_lead_days or 0))
        rows = [ProbationReview(employee_id=emp.id, kind="decision", due_date=due)]
        if mid < due:
            rows.insert(0, ProbationReview(employee_id=emp.id, kind="checkin",
                                           day_no=(mid - _start_of(emp)).days, due_date=mid))
        db.add_all(rows)
        text = f"Your probation is extended to {d.new_end:%d %b %Y}."
    else:
        for r in _open(db, emp):
            r.status = "cancelled"
        emp.employment_status = "notice"
        text = "Your probation was not confirmed. HR will talk to you about the next steps."
        from app.services import journeys
        for hid in journeys.hr_for(db, emp):
            notify(db, hid, title="Start the exit", category="task", link=f"/employees/{emp.id}", commit=False,
                   message=f"{emp.name} was not confirmed at the end of probation: start the exit "
                           f"(notice during probation: {p.notice_days} day(s)).")
    log_action(db, "probation_decided", hr.id, {"employee_id": emp.id, "outcome": d.outcome,
                                               "new_end": d.new_end.isoformat() if d.new_end else None},
               request=request, resource_type="employee", resource_id=emp.id)
    db.commit()
    if d.outcome in LETTERS:
        try:
            d.document_id = _letter(db, emp, d, hr, request)
            db.commit()
        except Exception:  # noqa: BLE001  (the decision stands; HR can make the letter on Documents)
            db.rollback()
            log.exception("probation letter for employee %s", emp.id)
    notify(db, emp.id, title="Probation", message=text, category="general",
           link="/documents" if d.document_id else "/", created_by=hr.id)
    _emit(db, "probation.decided", emp, {"outcome": d.outcome, "new_end": d.new_end.isoformat() if d.new_end else None})
    if d.outcome == "confirm":
        _emit(db, "employee.confirmed", emp, {"confirmed_on": today.isoformat()})
    return d


def send_back(db: Session, did: int, hr: Employee, note: str) -> ProbationDecision:
    from app.services.notification_service import notify
    note = (note or "").strip()
    if len(note) < 3:
        raise _err("note", "Say what to change")
    d = db.get(ProbationDecision, did)
    if d is None:
        raise HTTPException(404, "Decision not found")
    if d.status != "pending_hr":
        raise HTTPException(409, f"This decision is already {d.status.replace('_', ' ')}")
    d.status, d.decided_by, d.decided_at, d.hr_note = "sent_back", hr.id, datetime.utcnow(), note[:500]
    r = db.get(ProbationReview, d.review_id) if d.review_id else None
    if r is not None:
        r.status, r.note = "open", note[:500]
    db.commit()
    if d.recommended_by:
        notify(db, d.recommended_by, title="Probation decision sent back", category="task",
               message=f"HR sent back your recommendation for {d.employee.name}: {note}",
               link=f"/probation/reviews/{r.id}" if r else "/probation", created_by=hr.id)
    return d


def _grant_earned_leave(db: Session, emp: Employee, day: date) -> None:
    """leave_after_confirmation: this year's earned leave, from the month they are confirmed."""
    from app.models.leave import LeaveBalance
    from app.services import leave_types
    months_left = 12 - day.month + 1
    days = round(leave_types.days_of(db, "earned") * months_left / 12, 1)
    b = db.query(LeaveBalance).filter(LeaveBalance.employee_id == emp.id, LeaveBalance.year == day.year,
                                      LeaveBalance.leave_type == "earned").first()
    if b is None:
        db.add(LeaveBalance(employee_id=emp.id, year=day.year, leave_type="earned", total_days=days, used_days=0,
                            carried_days=0, lop_days=0))
    elif (b.total_days or 0) < days:
        b.total_days = days


def blocks_earned_leave(db: Session, emp: Employee | None) -> bool:
    return bool(emp and emp.employment_status == "probation" and policy_for(db, emp).leave_after_confirmation)


def blocks_loans(db: Session, emp: Employee | None) -> bool:
    return bool(emp and emp.employment_status == "probation" and policy_for(db, emp).loans_after_confirmation)


def _letter(db: Session, emp: Employee, d: ProbationDecision, hr: Employee, request) -> int | None:
    """The letter, made like any other (routers/documents), signed by HR and released to them."""
    from app.models.document import Document
    from app.routers import documents
    req = documents.DocumentRequest(employee_id=emp.id, document_type=LETTERS[d.outcome],
                                    effective_date=(date.today() if d.outcome == "confirm" else d.new_end).strftime("%d %B %Y"),
                                    note=None, last_working_day=None)
    documents.generate_document(req, request, db, hr)
    doc = (db.query(Document).filter(Document.employee_id == emp.id, Document.document_type == LETTERS[d.outcome])
           .order_by(Document.id.desc()).first())
    if doc is None:
        return None
    documents.sign_document(doc.id, request, db, hr)
    documents.publish_document(doc.id, request, db, hr)
    return doc.id


# ─────────────────────────────────────────────────────────────── the daily job

def run_daily(db: Session, today: date | None = None) -> dict:
    from app.services import journeys
    from app.services.notification_service import notify
    today = today or date.today()
    out = {"plans": ensure_plans(db), "reminders": 0, "escalations": 0}
    cache: dict = {}
    rows = (db.query(ProbationReview).filter(ProbationReview.status == "open", ProbationReview.due_date <= today).all())
    for r in rows:
        emp = r.employee
        if emp is None or not emp.is_active:
            continue
        heads = journeys.hr_for(db, emp, cache)
        what = "Probation decision" if r.kind == "decision" else f"Probation check-in (day {r.day_no})"
        link = f"/probation/reviews/{r.id}"
        mgr = db.get(Employee, emp.reporting_manager_id) if emp.reporting_manager_id else None
        if r.due_date == today and r.reminded < 1:
            for pid in ([mgr.id] if mgr else heads):
                notify(db, pid, title=f"{what} due today", message=f"{emp.name}.", category="task", link=link, commit=False)
            r.reminded = 1
            out["reminders"] += 1
            _emit(db, "probation.checkin_due", emp, {"kind": r.kind, "day": r.day_no, "due_date": r.due_date.isoformat()})
        elif r.due_date < today and r.reminded < 2:
            targets = set(heads)
            if mgr is not None:
                targets.add(mgr.id)
                if mgr.reporting_manager_id:
                    targets.add(mgr.reporting_manager_id)              # the skip-level manager
            late = (today - r.due_date).days
            for pid in targets:
                notify(db, pid, title=f"{what} overdue", category="task", link=link, commit=False,
                       message=f"{emp.name}: {late} day{'s' if late != 1 else ''} late"
                               + (f" ({mgr.name})" if mgr else " (no manager: HR)") + ".")
            r.reminded = 2
            out["escalations"] += 1
    out["early"] = _early_reminders(db, today, cache)
    db.commit()
    return out


EARLY_MAX = 60


def _early_reminders(db: Session, today: date, cache: dict) -> int:
    """§77: the policy's days before a probation decision (e.g. 14), the manager (or HR) is told once."""
    from app.models.workflow import ApprovalReminder
    from app.services import journeys
    from app.services.notification_service import notify
    sent = 0
    rows = (db.query(ProbationReview).filter(ProbationReview.status == "open", ProbationReview.kind == "decision",
                                             ProbationReview.due_date > today,
                                             ProbationReview.due_date <= today + timedelta(days=EARLY_MAX)).all())
    for r in rows:
        emp = r.employee
        if emp is None or not emp.is_active:
            continue
        days = int(policy_for(db, emp).early_reminder_days or 0)
        if not days or (r.due_date - today).days > days:
            continue
        if db.query(ApprovalReminder.id).filter_by(kind="probation_early", item_id=r.id, level=1).first():
            continue
        mgr = db.get(Employee, emp.reporting_manager_id) if emp.reporting_manager_id else None
        for pid in ([mgr.id] if mgr else journeys.hr_for(db, emp, cache)):
            notify(db, pid, title="Probation decision coming up", category="task", link=f"/probation/reviews/{r.id}",
                   message=f"{emp.name}: the decision is due on {r.due_date:%d %b %Y}.", commit=False)
        db.add(ApprovalReminder(kind="probation_early", item_id=r.id, level=1))
        sent += 1
    return sent


# ─────────────────────────────────────────────────────────────── views

def review_view(db: Session, r: ProbationReview, with_detail: bool = True) -> dict:
    emp = r.employee
    out = {"id": r.id, "kind": r.kind, "day_no": r.day_no, "due_date": r.due_date.isoformat(), "status": r.status,
           "overdue": r.status == "open" and r.due_date < date.today(), "note": r.note,
           "submitted_at": r.submitted_at.isoformat() if r.submitted_at else None,
           "employee": {"id": emp.id, "name": emp.name, "employee_code": emp.employee_code,
                        "designation": emp.designation, "probation_end": emp.probation_end.isoformat() if emp.probation_end else None}}
    if with_detail:
        out.update(ratings=r.ratings, answers=r.answers, comment=r.comment,
                   attendance=r.attendance or (attendance_summary(db, emp, _start_of(emp), r.due_date)
                                               if r.status == "open" else None))
        if r.kind == "decision":
            p = policy_for(db, emp)
            out["extension_left"] = max(0, (p.max_extension_days or 0) - (emp.probation_extended_days or 0))
            last = (db.query(ProbationDecision).filter(ProbationDecision.review_id == r.id)
                    .order_by(ProbationDecision.id.desc()).first())
            out["decision"] = decision_view(last, None, True) if last else None       # this decision's own outcome
            out["checkins"] = [review_view(db, x, True) for x in
                               db.query(ProbationReview).filter(ProbationReview.employee_id == emp.id,
                                                                ProbationReview.kind == "checkin",
                                                                ProbationReview.status == "submitted")
                               .order_by(ProbationReview.due_date)]
    return out


def decision_view(d: ProbationDecision, names: dict | None = None, full: bool = True) -> dict:
    names = names or {}
    out = {"id": d.id, "outcome": d.outcome, "status": d.status, "old_end": d.old_end.isoformat() if d.old_end else None,
           "new_end": d.new_end.isoformat() if d.new_end else None, "extend_days": d.extend_days,
           "decided_at": d.decided_at.isoformat() if d.decided_at else None, "document_id": d.document_id}
    if full:
        out.update(reason=d.reason, hr_note=d.hr_note, recommended_by=names.get(d.recommended_by),
                   recommended_at=d.recommended_at.isoformat() if d.recommended_at else None,
                   decided_by=names.get(d.decided_by))
    return out


def employee_view(db: Session, emp: Employee, full: bool) -> dict:
    """full=False (the employee themselves): status, dates, outcomes and letters only."""
    reviews = (db.query(ProbationReview).filter(ProbationReview.employee_id == emp.id)
               .order_by(ProbationReview.due_date, ProbationReview.id).all())
    decisions = (db.query(ProbationDecision).filter(ProbationDecision.employee_id == emp.id)
                 .order_by(ProbationDecision.id).all())
    ids = {x for d in decisions for x in (d.recommended_by, d.decided_by) if x}
    names = {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_(ids))} if ids else {}
    p = policy_for(db, emp)
    out = {"employee_id": emp.id, "name": emp.name, "status": emp.employment_status,
           "joined": _start_of(emp).isoformat() if emp.join_date else None,
           "probation_end": emp.probation_end.isoformat() if emp.probation_end else None,
           "confirmed_on": emp.confirmed_on.isoformat() if emp.confirmed_on else None,
           "extended_days": emp.probation_extended_days or 0,
           "decisions": [decision_view(d, names, full) for d in decisions if full or d.status == "approved"]}
    if full:
        out["policy"] = policy_view(p)
        out["reviews"] = [review_view(db, r, False) for r in reviews]
        out["pending"] = next((decision_view(d, names) for d in decisions if d.status == "pending_hr"), None)
    return out


def _emit(db: Session, event: str, emp: Employee, extra: dict) -> None:
    try:
        from app.services import webhooks
        webhooks.emit(db, event, {**webhooks.employee_data(emp), **extra})
    except Exception:  # noqa: BLE001
        log.exception("event %s", event)
