"""
Phase 10 B: one inbox for what a person has to act on, from every module.

Each item: {kind, id, title, subtitle, employee, created_at, overdue, link, actions}
`actions` are the module's own endpoints (the same permission checks run there):
the Inbox page calls them, one by one or for many items at once.

  managers: leave, overtime and corrections of their direct reports
  HR:       the same for everyone in scope, plus access requests, unmatched faces,
            draft payroll, login sheets waiting, open safety incidents, failing webhooks
"""
from datetime import datetime, timedelta

from sqlalchemy.orm import Session, joinedload

from app.core.permissions import TEAM_LEAVE_APPROVE, TEAM_TIMESHEET_APPROVE, has_permission
from app.models.employee import Employee
from app.models.leave import LeaveRequest

OVERDUE_HOURS = 48          # a request waiting this long is shown as overdue


def _leave_pay_note(r, lt) -> str:
    """" · unpaid" (LOP days, or an unpaid type) or " · part paid" (half pay or pay steps)."""
    if r.is_lop or (lt is not None and lt.pay == "unpaid" and not any(s > 0 for _, s in lt.pay_tiers)):
        return " · unpaid"
    return " · part paid" if lt is not None and lt.pays_less else ""


def _day(d) -> str:
    """"14 Jun" this year, "14 Jun 2034" otherwise."""
    from datetime import date
    return f"{d:%d %b}" if d.year == date.today().year else f"{d:%d %b %Y}"


def _emp(e: Employee | None) -> dict | None:
    return {"id": e.id, "name": e.name, "employee_code": e.employee_code} if e else None


def _iso(d) -> str | None:
    return d.isoformat() + ("Z" if isinstance(d, datetime) and d.tzinfo is None else "") if d else None


def _overdue(created) -> bool:
    return bool(created) and isinstance(created, datetime) and datetime.utcnow() - created > timedelta(hours=OVERDUE_HOURS)


def _decide(kind: str, method: str, base: str, note: bool) -> list[dict]:
    return [{"action": "approve", "method": method, "path": f"{base}/approve", "needs_note": False},
            {"action": "reject", "method": method, "path": f"{base}/reject", "needs_note": note}]


def items_for(db: Session, user: Employee) -> list[dict]:
    from app.services import timesheet_service
    from app.services.approval_routes import unrouted          # §78 A: routed requests are listed by their route
    out: list[dict] = []
    hr = user.role == "admin"
    team = None if hr else set(timesheet_service.scope_ids(user, db) or [])

    def mine(emp_id: int) -> bool:
        return emp_id != user.id and (team is None or emp_id in team)

    def theirs(col):
        """Stage 4: the same rule as mine(), in SQL, so the limit applies to this person's items (a manager
        missed theirs when more than 500 were open company-wide)."""
        return (col != user.id) if team is None else col.in_(sorted(team - {user.id}) or [-1])

    if has_permission(user.role, TEAM_LEAVE_APPROVE):
        from app.services import leave_types
        cat = leave_types.catalog(db)              # 38 A: the type's name (a hidden one: "Leave" to non-approvers)
        statuses = ("pending", "pending_hr") if hr else ("pending",)
        for r in (db.query(LeaveRequest).options(joinedload(LeaveRequest.employee))
                  .filter(LeaveRequest.status.in_(statuses), theirs(LeaveRequest.employee_id))
                  .filter(unrouted("leave", LeaveRequest.id))
                  .order_by(LeaveRequest.created_at).limit(500)):
            if not mine(r.employee_id):
                continue
            days = f"{r.days_requested:g} day(s)" if r.days_requested else f"{r.hours or 0:g} h"
            when = (f"{_day(r.start_date)}" if r.start_date == r.end_date else f"{_day(r.start_date)} – {_day(r.end_date)}")
            out.append({"kind": "leave", "id": r.id, "title": f"Leave: {r.employee.name if r.employee else ''}",
                        "subtitle": f"{leave_types.label_for(db, r.leave_type, user, r.employee_id, cat=cat)} · {days} · {when}"
                                    + (" · needs HR" if r.status == "pending_hr" else "")
                                    + _leave_pay_note(r, cat.get(r.leave_type)),
                        "employee": _emp(r.employee), "created_at": _iso(r.created_at), "overdue": _overdue(r.created_at),
                        "link": "/leaves", "actions": _decide("leave", "PUT", f"/api/leaves/{r.id}", True)})

    if has_permission(user.role, TEAM_TIMESHEET_APPROVE):
        from app.models.org import OvertimeApproval
        from app.models.timesheet import AttendanceCorrection
        for r in (db.query(OvertimeApproval).options(joinedload(OvertimeApproval.employee))
                  .filter(unrouted("overtime", OvertimeApproval.id))
                  .filter(OvertimeApproval.status == "pending", theirs(OvertimeApproval.employee_id)).limit(500)):
            if not mine(r.employee_id):
                continue
            created = getattr(r, "created_at", None)
            out.append({"kind": "overtime", "id": r.id, "title": f"Overtime: {r.employee.name if r.employee else ''}",
                        "subtitle": f"{r.hours:g} h on {_day(r.date)}" + (f" · {r.reason}" if getattr(r, "reason", None) else ""),
                        "employee": _emp(r.employee), "created_at": _iso(created), "overdue": _overdue(created),
                        "link": "/compliance?tab=overtime", "actions": _decide("overtime", "POST", f"/api/overtime/{r.id}", True)})
        for c in (db.query(AttendanceCorrection).options(joinedload(AttendanceCorrection.employee))
                  .filter(unrouted("correction", AttendanceCorrection.id))
                  .filter(AttendanceCorrection.status == "pending", theirs(AttendanceCorrection.employee_id)).limit(500)):
            if not mine(c.employee_id):
                continue
            out.append({"kind": "correction", "id": c.id, "title": f"Attendance correction: {c.employee.name if c.employee else ''}",
                        "subtitle": f"{_day(c.date)}" + (f" · {c.reason}" if c.reason else ""),
                        "employee": _emp(c.employee), "created_at": _iso(c.created_at), "overdue": _overdue(c.created_at),
                        "link": "/timesheets", "actions": _decide("correction", "POST", f"/api/attendance/corrections/{c.id}", True)})
    from app.services import approval_routes                 # §78 A: routed requests, for the current step's approvers
    out.extend(approval_routes.inbox_items(db, user))

    if hr:
        for e in (db.query(Employee).filter(Employee.access_requested_at.isnot(None), Employee.is_active == False)  # noqa: E712
                  .limit(200)):
            out.append({"kind": "access_request", "id": e.id, "title": f"Portal access: {e.name}",
                        "subtitle": "Asks for HR access", "employee": _emp(e), "created_at": _iso(e.access_requested_at),
                        "overdue": _overdue(e.access_requested_at), "link": "/employees",
                        "actions": _decide("access", "POST", f"/api/access-requests/{e.id}", False)})
        out.extend(_hr_reminders(db))
    out.extend(_journey_tasks(db, user, hr))
    out.extend(_exit_items(db, user, hr))                    # Phase 13
    from app.services import expenses                        # Phase 14 A
    out.extend(expenses.inbox_items(db, user, hr))
    from app.services import helpdesk                        # Phase 14 B
    out.extend(helpdesk.inbox_items(db, user))
    from app.services import vault                           # Phase 14 D: policies to read, documents to check
    out.extend(vault.inbox_items(db, user))
    from app.services import profile_changes                 # Phase 14 F: profile changes to approve
    out.extend(profile_changes.inbox_items(db, user))
    from app.services import performance                     # Phase 15 B: reviews, peer feedback, PIPs
    out.extend(performance.inbox_items(db, user))
    from app.services import job_changes                     # Phase 15 D: job changes to approve, pay revisions
    out.extend(job_changes.inbox_items(db, user))
    from app.services import succession                      # §74: successors managers proposed
    out.extend(succession.inbox_items(db, user))
    from app.services import surveys                         # Phase 16 A: surveys to answer
    out.extend(surveys.inbox_items(db, user))
    from app.services import disclosures                     # §80 D7: disclosures to fill; HR: rounds overdue
    out.extend(disclosures.inbox_items(db, user))
    from app.services import feed                            # Phase 16 B: reported comments (HR), award nominations (managers)
    out.extend(feed.inbox_items(db, user))
    from app.services import okr                             # Phase 15 C: check-ins due, feedback asked, 1:1s today/tomorrow
    out.extend(okr.inbox_items(db, user))
    from app.services import recruit_vacancies               # 29 B-C: requisitions to approve, applicants needing HR
    out.extend(recruit_vacancies.inbox_items(db, user))
    from app.services import manpower                        # 34 B: headcount plans to approve
    out.extend(manpower.inbox_items(db, user))
    from app.services import signatories                                # 48 A5: letters to sign for the company
    out.extend(signatories.inbox_items(db, user))
    from app.services import gate                            # 33: gate passes, material passes, visitors for me
    out.extend(gate.inbox_items(db, user))
    from app.services import supplies                        # §76: requests, issues, orders, adjustments
    out.extend(supplies.inbox_items(db, user))
    from app.services import job_template_versions, privacy_requests   # §77: JD proposals, privacy requests
    out.extend(job_template_versions.inbox_items(db, user))
    out.extend(privacy_requests.inbox_items(db, user))
    from app.services import learning                        # 34 J: courses due
    out.extend(learning.inbox_items(db, user))
    from app.services import access_review                   # 34 K: people to confirm
    out.extend(access_review.inbox_items(db, user))
    from app.services import contract_labour                 # 36: licences, caps, work orders
    out.extend(contract_labour.inbox_items(db, user))
    from app.services import discipline                      # 43 B: notices to answer, cases to decide
    out.extend(discipline.inbox_items(db, user))
    from app.services import payroll_checks                  # Phase 5: new hires for Payroll to check
    out.extend(payroll_checks.inbox_items(db, user))
    if hr:                                                   # Phase 7: runs to approve, payslips to finalise
        from app.services import incentives, payroll_controls
        out.extend(incentives.inbox_items(db, user))
        out.extend(payroll_controls.inbox_items(db, user))
    out.extend(_probation_items(db, user, hr, mine, team))              # Phase 12
    out.extend(_internship_items(db, user, hr))                         # internships (§11)
    out = _for_custom_role(db, user, out)
    out.sort(key=lambda i: (not i["overdue"], i["created_at"] or ""))
    return out


# 28 K: the area of each HR item; a custom role sees only its areas' items (and its own team's)
_KIND_AREA = {"leave": "leave", "overtime": "attendance", "correction": "attendance", "access_request": "employees",
              "probation_review": "joining", "probation_decision": "joining", "internship_review": "joining",
              "exit": "joining", "unmatched_faces": "attendance", "payroll_draft": "payroll",
              "login_sheet": "employees", "incident": "attendance", "webhook_failing": "organisation",
              "contract_labour": "compliance", "discipline": "relations", "payroll_check": "payroll",
              "payroll_check_returned": "employees", "incentive_run": "payroll",
              "incentive_line": "payroll", "incentive_returned": "payroll", "payroll_sent": "payroll"}
_KIND_AREA["successor_proposed"] = "succession"                     # §74
_KIND_AREA["jd_proposal"] = "hiring"                               # §77
_KIND_AREA["privacy_request"] = "privacy"                         # §77
_KIND_AREA["disclosure_overdue"] = "disclosures"                  # §80 D7


def _for_custom_role(db: Session, user: Employee, items: list[dict]) -> list[dict]:
    from app.core.permissions import area_level, custom_role_of
    if custom_role_of(user) is None:
        return items
    team = {i for (i,) in db.query(Employee.id).execution_options(skip_scope=True)
            .filter(Employee.reporting_manager_id == user.id)}
    return [i for i in items if i["kind"] not in _KIND_AREA or area_level(user, _KIND_AREA[i["kind"]]) != "none"
            or (i.get("employee") or {}).get("id") in team]


def _probation_items(db: Session, user: Employee, hr: bool, mine, team: set | None = None) -> list[dict]:
    """Phase 12: check-ins and decisions due within a week (the manager's; HR: people with no
    manager) and, for HR, recommendations waiting for approval."""
    from datetime import date, timedelta

    from sqlalchemy import or_

    from app.models.probation import ProbationDecision, ProbationReview
    today = date.today()
    out = []
    # Stage 4: whose reviews, in SQL (before the limit): the manager's team; HR: people with no manager, or theirs
    whose = (or_(Employee.reporting_manager_id.is_(None), Employee.reporting_manager_id == user.id) if hr
             else Employee.id.in_(sorted((team or set()) - {user.id}) or [-1]))
    for r in (db.query(ProbationReview).options(joinedload(ProbationReview.employee))
              .join(Employee, Employee.id == ProbationReview.employee_id)
              .filter(ProbationReview.status == "open",
                      or_(ProbationReview.due_date <= today + timedelta(days=7), ProbationReview.note.isnot(None)),
                      Employee.is_active == True, Employee.id != user.id, whose)  # noqa: E712
              .order_by(ProbationReview.due_date).limit(300)):
        e = r.employee
        if e is None or not e.is_active or e.id == user.id:
            continue
        if not ((not hr and mine(e.id) and e.reporting_manager_id is not None)
                or (hr and (e.reporting_manager_id is None or e.reporting_manager_id == user.id))):
            continue
        what = "Probation decision" if r.kind == "decision" else f"Probation check-in (day {r.day_no})"
        out.append({"kind": "probation_review", "id": r.id, "title": f"{what}: {e.name}",
                    "subtitle": f"due {_day(r.due_date)}" + (f" · probation ends {_day(e.probation_end)}" if e.probation_end else "")
                                + (f" · sent back: {r.note}" if r.note else ""),
                    "employee": _emp(e), "created_at": _iso(r.created_at), "overdue": r.due_date < today,
                    "link": f"/probation/reviews/{r.id}", "actions": []})
    if hr:
        labels = {"confirm": "Confirm", "extend": "Extend the probation", "not_confirmed": "Not confirmed"}
        for d in (db.query(ProbationDecision).options(joinedload(ProbationDecision.employee))
                  .filter(ProbationDecision.status == "pending_hr").order_by(ProbationDecision.recommended_at).limit(200)):
            e = d.employee
            if e is None:
                continue
            by = db.get(Employee, d.recommended_by) if d.recommended_by else None
            out.append({"kind": "probation_decision", "id": d.id, "title": f"{labels[d.outcome]}: {e.name}",
                        "subtitle": (f"{by.name} recommends" if by else "Recommended")
                                    + (f" · to {_day(d.new_end)}" if d.new_end else "")
                                    + (f" · {d.reason}" if d.reason else ""),
                        "employee": _emp(e), "created_at": _iso(d.recommended_at), "overdue": False,
                        "link": f"/probation/employees/{e.id}",
                        "actions": [{"action": "approve", "method": "POST", "path": f"/api/probation/decisions/{d.id}/approve",
                                     "needs_note": False},
                                    {"action": "reject", "method": "POST", "path": f"/api/probation/decisions/{d.id}/reject",
                                     "needs_note": True, "note_required": True, "label": "Send back"}]})
    return out


def _internship_items(db: Session, user: Employee, hr: bool) -> list[dict]:
    """Internship reviews due within a week: the mentor's (no mentor: the manager's; HR sees
    the ones nobody else can do)."""
    from datetime import date, timedelta

    from sqlalchemy import and_, or_

    from app.models.internship import Internship, InternshipReview
    from app.services import internship as svc
    today = date.today()
    out = []
    # Stage 4: the owner (the mentor, else the manager) in SQL, before the limit
    owner_is = or_(Internship.mentor_id == user.id,
                   and_(Internship.mentor_id.is_(None), Employee.reporting_manager_id == user.id))
    if hr:
        owner_is = or_(owner_is, and_(Internship.mentor_id.is_(None), Employee.reporting_manager_id.is_(None)))
    for r in (db.query(InternshipReview).join(Internship, Internship.id == InternshipReview.internship_id)
              .join(Employee, Employee.id == Internship.employee_id)
              .filter(InternshipReview.status == "open", Internship.status.in_(svc.OPEN),
                      InternshipReview.due_date <= today + timedelta(days=7), Employee.id != user.id, owner_is)
              .order_by(InternshipReview.due_date).limit(300)):
        i = r.internship
        e = i.employee
        if e is None or e.id == user.id:
            continue
        owner = i.mentor_id or e.reporting_manager_id
        if not (owner == user.id or (hr and owner is None)):
            continue
        what = {"mid": "Mid-internship review", "final": "Final internship review"}.get(r.kind, "Internship review")
        out.append({"kind": "internship_review", "id": r.id, "title": f"{what}: {e.name}",
                    "subtitle": f"due {_day(r.due_date)}" + (f" · ends {_day(i.end_date)}" if i.end_date else ""),
                    "employee": _emp(e), "created_at": _iso(r.created_at), "overdue": r.due_date < today,
                    "link": f"/interns/{i.id}?review={r.id}", "actions": []})
    return out


def _exit_items(db: Session, user: Employee, hr: bool) -> list[dict]:
    """Phase 13: a resignation for the manager to acknowledge; for HR to approve (it needs the last day: open it)."""
    from app.models.exit import ExitCase
    out = []
    q = db.query(ExitCase).filter(ExitCase.status.in_(("requested", "acknowledged")), ExitCase.employee_id != user.id)
    if not hr:      # Stage 4: a manager's resignations to acknowledge, in SQL (before the limit)
        q = q.filter(ExitCase.status == "requested", ExitCase.manager_id == user.id)
    rows = q.limit(200).all()
    for c in rows:
        e = c.employee
        if e is None or e.id == user.id:
            continue
        mine = c.status == "requested" and (c.manager_id == user.id)
        if not (mine or hr):
            continue
        wants = f"wants {_day(c.requested_last_day)}" if c.requested_last_day else ""
        actions = ([{"action": "approve", "method": "POST", "path": f"/api/exits/{c.id}/acknowledge", "needs_note": False,
                     "label": "Acknowledge"}] if mine else [])
        out.append({"kind": "exit", "id": c.id,
                    "title": f"{'Resignation' if c.kind == 'resignation' else 'Exit'}: {e.name}",
                    "subtitle": " · ".join(x for x in (wants, f"notice {c.notice_days} days",
                                                       "acknowledged by the manager" if c.status == "acknowledged" else "")
                                           if x),
                    "employee": _emp(e), "created_at": _iso(c.created_at), "overdue": False,
                    "link": f"/exits/{c.id}", "actions": actions})
    return out


def _journey_tasks(db: Session, user: Employee, hr: bool) -> list[dict]:
    """Phase 11 A: my journey tasks due within a week or late (HR: also the unassigned ones).
    A tick-box task can be done from here; the rest open the journey."""
    from datetime import date, timedelta

    from sqlalchemy import or_

    from app.models.journey import Journey, JourneyTask
    today = date.today()
    q = (db.query(JourneyTask).join(Journey).filter(Journey.status == "active", JourneyTask.status == "open",
                                                    JourneyTask.due_date <= today + timedelta(days=7)))
    q = q.filter(or_(JourneyTask.assignee_id == user.id, JourneyTask.assignee_id.is_(None))) if hr \
        else q.filter(JourneyTask.assignee_id == user.id)
    out = []
    for t in q.order_by(JourneyTask.due_date).limit(200):
        p = t.journey.employee
        quick = t.type == "checklist" or (t.type == "acknowledge" and p is not None and p.id == user.id)
        out.append({"kind": "journey_task", "id": t.id, "title": f"{t.title}: {t.journey.subject_name or 'a joiner'}",
                    "subtitle": f"{t.journey.template_name} · due {_day(t.due_date)}"
                                + ("" if t.assignee_id else " · no one assigned"),
                    "employee": _emp(p) if p else None,
                    # when the step was set (the journey started), not its due day ("21 hours ago" for a step due today)
                    "created_at": (t.journey.created_at.isoformat() if t.journey.created_at else t.due_date.isoformat()),
                    "overdue": t.due_date < today, "link": f"/journeys/{t.journey_id}",
                    "actions": [{"action": "done", "method": "POST", "path": f"/api/journeys/tasks/{t.id}/done",
                                 "needs_note": False}] if quick else []})
    return out


def _hr_reminders(db: Session) -> list[dict]:
    """Things HR should look at (no approve button: they open the page)."""
    from sqlalchemy import func

    from app.models.device import UnmatchedFace
    from app.models.imports import ImportBatch
    from app.models.integrations import Webhook
    from app.models.payroll import PayrollRecord
    from app.models.shopfloor import SafetyIncident
    out = []
    n = db.query(func.count(UnmatchedFace.id)).filter(UnmatchedFace.status == "open").scalar() or 0
    if n:
        out.append({"kind": "unmatched_faces", "id": 0, "title": f"{n} unknown face(s) on the cameras",
                    "subtitle": "Link them to employees or ignore them", "employee": None, "created_at": None,
                    "overdue": False, "link": "/devices?tab=unmatched", "actions": []})
    for year, month, cnt in (db.query(PayrollRecord.year, PayrollRecord.month, func.count(PayrollRecord.id))
                             .filter(PayrollRecord.status == "draft").group_by(PayrollRecord.year, PayrollRecord.month)
                             .order_by(PayrollRecord.year.desc(), PayrollRecord.month.desc()).limit(3)):
        out.append({"kind": "payroll_draft", "id": year * 100 + month, "title": f"Payroll {month:02d}/{year}: {cnt} draft(s)",
                    "subtitle": "Check and finalise them", "employee": None, "created_at": None, "overdue": False,
                    "link": "/payroll?tab=run", "actions": []})
    for b in db.query(ImportBatch).filter(ImportBatch.credentials.isnot(None)).limit(20):
        out.append({"kind": "login_sheet", "id": b.id, "title": f"Login sheet waiting: {b.file_name or 'import'}",
                    "subtitle": f"{b.created_count} new employee(s) need their temporary password",
                    "employee": None, "created_at": _iso(b.created_at), "overdue": _overdue(b.created_at),
                    "link": "/employees/import", "actions": []})
    for i in db.query(SafetyIncident).filter(SafetyIncident.status == "open").order_by(SafetyIncident.occurred_at).limit(50):
        out.append({"kind": "incident", "id": i.id, "title": f"Safety: {i.kind.replace('_', ' ')}",
                    "subtitle": i.description[:120], "employee": None, "created_at": _iso(i.occurred_at),
                    "overdue": _overdue(i.occurred_at), "link": "/shop-floor?tab=safety", "actions": []})
    for w in db.query(Webhook).filter(Webhook.is_active == True, Webhook.failures >= 3):  # noqa: E712
        out.append({"kind": "webhook_failing", "id": w.id, "title": f"Webhook failing: {w.name}",
                    "subtitle": f"{w.failures} failures in a row (last: {w.last_status})", "employee": None,
                    "created_at": _iso(w.last_delivery_at), "overdue": True, "link": "/integrations?tab=webhooks",
                    "actions": []})
    return out


def search(db: Session, user: Employee, q: str) -> dict:
    """People (HR: in scope; managers: their team; everyone: a directory of names and
    jobs only), and for HR sites, shifts and lines."""
    from sqlalchemy import or_

    from app.models.employee import NO_EMAIL_DOMAIN
    q = (q or "").strip()
    if len(q) < 2:
        return {"employees": [], "places": []}
    like = f"%{q}%"
    from app.services.candidates import _bare
    digits = "".join(ch for ch in q if ch.isdigit())
    phone_like = f"%{digits}%" if len(digits) >= 4 else None      # "98444" finds "+91 98444 12345"
    from sqlalchemy import and_

    from app.services import field_security
    hr = user.role == "admin"
    team = set()
    if user.role == "manager":
        from app.services import timesheet_service
        team = set(timesheet_service.scope_ids(user, db) or [])
    # the code, e-mail and phone are searched only where the viewer may see them (no guessing digit by digit)
    contact = or_(Employee.employee_code.ilike(like), Employee.email.ilike(like))
    if not hr:
        contact = and_(contact, Employee.id.in_([user.id, *team]))
    phone = or_(Employee.phone.ilike(like), *([_bare(Employee.phone).like(phone_like)] if phone_like else []))
    if not field_security.can_see(db, user, "phone"):
        shown = or_(Employee.id == user.id, Employee.directory_show_phone == True)  # noqa: E712
        if user.role in ("manager", "admin"):
            shown = or_(shown, Employee.reporting_manager_id == user.id)
        phone = and_(phone, shown)
    emp_q = db.query(Employee).filter(Employee.is_active == True,  # noqa: E712
                                      or_(Employee.name.ilike(like), Employee.designation.ilike(like), contact, phone))
    rows = emp_q.order_by(Employee.name).limit(8).all()
    employees = []
    for e in rows:
        full = hr or e.id in team or e.id == user.id
        employees.append({"id": e.id, "name": e.name, "employee_code": e.employee_code if full else None,
                          "designation": e.designation, "department": e.department,
                          "email": e.email if full and not e.email.endswith("@" + NO_EMAIL_DOMAIN) else None,
                          "link": f"/employees/{e.id}" if hr else None})
    places = []
    if hr:
        from app.models.location import Location
        from app.models.shift import Shift
        from app.models.shopfloor import ProductionLine
        for l in db.query(Location).filter(Location.name.ilike(like), Location.is_active == True).limit(4):  # noqa: E712
            places.append({"kind": "site", "id": l.id, "name": l.name, "link": "/organisation"})
        for s in db.query(Shift).filter(Shift.name.ilike(like), Shift.is_active == True).limit(4):  # noqa: E712
            places.append({"kind": "shift", "id": s.id, "name": s.name, "link": "/shifts"})
        for p in db.query(ProductionLine).filter(ProductionLine.name.ilike(like), ProductionLine.is_active == True).limit(4):  # noqa: E712
            places.append({"kind": "line", "id": p.id, "name": p.name, "link": "/shop-floor?tab=lines"})
        # Phase 11: joiners (not employees yet), by name, job or phone
        from app.models.candidate import Candidate
        cq = db.query(Candidate).filter(or_(Candidate.name.ilike(like), Candidate.designation.ilike(like),
                                            *([_bare(Candidate.phone).like(phone_like)] if phone_like else [])))
        for c in cq.order_by(Candidate.joining_date.desc()).limit(5):
            places.append({"kind": "joiner", "id": c.id, "name": f"{c.name} · {c.designation} ({c.status})",
                           "link": f"/joiners/{c.id}"})
    return {"employees": employees, "places": places}
