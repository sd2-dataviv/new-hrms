"""
§77 (§66 phase 11): the privacy request register (access, correction, deletion, objection, other).

  file_mine(emp, kind, details)       an employee files one from My Privacy (their HR is told)
  record(hr, data)                    HR records one that came by e-mail, letter or in person (maybe someone outside)
  act(req, hr, action, ...)           start (owner) / note / extend (a later due day with a reason) / done / refuse
                                      (done and refuse need the outcome); every step in the history and the audit log
  anonymise(req, hr)                  a deletion for a former employee not on legal hold, through retention.anonymise
  export(req, hr)                     an access request: the person's data as the My Data ZIP, for HR to send
  run_daily()                         HR is told 5 days before the due day and when it is overdue, each once
  Due day: received + the setting's days (30 by default, Privacy → Requests settings).
"""
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.errors import AppError
from app.models.employee import Employee
from app.models.privacy import REQUEST_KINDS, PrivacyRequest
from app.services.audit_service import log_action

SETTINGS_KEY = "privacy_requests"
DEFAULT_DAYS = 30
OPEN = ("open", "in_progress")
WARN_DAYS = 5
KEEP_YEARS = 7                       # a closed request is kept this long (retention.run_daily)


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def settings_of(db: Session) -> dict:
    import json
    from app.models.app_setting import AppSetting
    row = db.get(AppSetting, SETTINGS_KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    days = saved.get("days")
    return {"days": int(days) if isinstance(days, int) and 1 <= days <= 90 else DEFAULT_DAYS}


def save_settings(db: Session, days: int) -> dict:
    import json
    from app.models.app_setting import AppSetting
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 90:
        raise _err("days", "1 to 90 days")
    row = db.get(AppSetting, SETTINGS_KEY)
    if row is None:
        db.add(AppSetting(key=SETTINGS_KEY, value=json.dumps({"days": days})))
    else:
        row.value = json.dumps({"days": days})
    db.commit()
    return settings_of(db)


def _iso(d):
    return d.isoformat(timespec="seconds") if isinstance(d, datetime) else d.isoformat() if d else None


def due(r: PrivacyRequest) -> date:
    return r.extended_to or r.due_on


def view(db: Session, r: PrivacyRequest, hr: bool = True) -> dict:
    names = {e.id: e.name for e in db.query(Employee).execution_options(skip_scope=True)
             .filter(Employee.id.in_([i for i in {r.owner_id, r.closed_by} if i] or [-1]))}
    left = (due(r) - date.today()).days
    out = {"id": r.id, "kind": r.kind, "status": r.status, "details": r.details, "received_at": _iso(r.received_at),
           "due_on": _iso(due(r)), "days_left": left, "overdue": r.status in OPEN and left < 0,
           "extended_to": _iso(r.extended_to), "outcome": r.outcome, "closed_at": _iso(r.closed_at)}
    if hr:
        out.update(employee_id=r.employee_id, requester_name=r.requester_name, requester_contact=r.requester_contact,
                   channel=r.channel, owner=names.get(r.owner_id), owner_id=r.owner_id,
                   extension_reason=r.extension_reason, closed_by=names.get(r.closed_by), history=r.history or [])
    return out


def _new(db: Session, by: Employee, *, kind: str, details: str, employee_id: int | None, name: str,
         contact: str | None, channel: str, received: datetime | None = None) -> PrivacyRequest:
    if kind not in REQUEST_KINDS:
        raise _err("kind", "access, correction, deletion, objection or other")
    details = (details or "").strip()
    if len(details) < 5:
        raise _err("details", "Say what is asked (5 characters or more)")
    received = received or datetime.utcnow()
    r = PrivacyRequest(kind=kind, employee_id=employee_id, requester_name=(name or "").strip()[:120] or "Unknown",
                       requester_contact=(contact or "").strip()[:150] or None, details=details[:4000],
                       channel=channel, received_at=received,
                       due_on=received.date() + timedelta(days=settings_of(db)["days"]),
                       history=[{"at": _iso(datetime.utcnow()), "by": by.name, "action": "received", "note": None}],
                       created_by=by.id)
    db.add(r)
    db.flush()
    return r


def file_mine(db: Session, emp: Employee, kind: str, details: str, request=None) -> dict:
    from app.services import notification_service, org_scope
    open_same = (db.query(PrivacyRequest.id).filter(PrivacyRequest.employee_id == emp.id, PrivacyRequest.kind == kind,
                                                     PrivacyRequest.status.in_(OPEN)).first())
    if open_same is not None:
        raise AppError(409, "You already have an open request of this kind", code="request_open")
    r = _new(db, emp, kind=kind, details=details, employee_id=emp.id, name=emp.name, contact=emp.email, channel="app")
    log_action(db, "privacy_request_filed", emp.id, {"request_id": r.id, "kind": kind}, request=request,
               resource_type="privacy_request", resource_id=r.id)
    db.commit()
    for pid in org_scope.hr_covering(db, emp):
        notification_service.notify(db, pid, "Privacy request", f"{emp.name}: {kind}, due {r.due_on:%d %b %Y}.",
                                    category="approval", link=f"/privacy/admin?tab=requests&id={r.id}")
    return view(db, r, hr=False)


def mine(db: Session, emp: Employee) -> list[dict]:
    rows = (db.query(PrivacyRequest).filter(PrivacyRequest.employee_id == emp.id)
            .order_by(PrivacyRequest.id.desc()).limit(50).all())
    return [view(db, r, hr=False) for r in rows]


def record(db: Session, hr: Employee, data: dict, request=None) -> dict:
    emp = None
    if data.get("employee_id"):
        emp = db.get(Employee, data["employee_id"])
        if emp is None:
            raise _err("employee_id", "Not a known person")
    received = data.get("received_at")
    if received is not None and received.date() > date.today():
        raise _err("received_at", "Not a day in the future")
    r = _new(db, hr, kind=data.get("kind"), details=data.get("details"), employee_id=emp.id if emp else None,
             name=data.get("requester_name") or (emp.name if emp else ""), contact=data.get("requester_contact"),
             channel=data.get("channel") or "email", received=received)
    log_action(db, "privacy_request_recorded", hr.id, {"request_id": r.id, "kind": r.kind}, request=request,
               resource_type="privacy_request", resource_id=r.id)
    db.commit()
    return view(db, r)


def list_for_hr(db: Session, status: str | None = None, kind: str | None = None) -> list[dict]:
    q = db.query(PrivacyRequest)
    if status == "open":
        q = q.filter(PrivacyRequest.status.in_(OPEN))
    elif status:
        q = q.filter(PrivacyRequest.status == status)
    if kind:
        q = q.filter(PrivacyRequest.kind == kind)
    return [view(db, r) for r in q.order_by(PrivacyRequest.due_on, PrivacyRequest.id).limit(500).all()]


def _step(r: PrivacyRequest, hr: Employee, action: str, note: str | None) -> None:
    r.history = [*(r.history or []), {"at": _iso(datetime.utcnow()), "by": hr.name, "action": action,
                                       "note": (note or "").strip()[:500] or None}]
    flag_modified(r, "history")


def act(db: Session, r: PrivacyRequest, hr: Employee, action: str, note: str | None = None,
        extend_to: date | None = None, owner_id: int | None = None, request=None) -> dict:
    if r.status not in OPEN and action != "note":
        raise AppError(409, f"This request is {r.status.replace('_', ' ')}", code="request_closed")
    note = (note or "").strip()
    if action == "start":
        owner = db.get(Employee, owner_id) if owner_id else hr
        if owner is None or owner.role != "admin":
            raise _err("owner_id", "Choose an HR person")
        r.status, r.owner_id = "in_progress", owner.id
    elif action == "extend":
        if extend_to is None or extend_to <= due(r):
            raise _err("extend_to", "A day after the current due day")
        if len(note) < 5:
            raise _err("note", "Say why it needs longer")
        r.extended_to, r.extension_reason = extend_to, note[:300]
    elif action in ("done", "refuse"):
        if len(note) < 5:
            raise _err("note", "Write the outcome (what was done, or why it is refused)")
        r.status, r.outcome = ("done" if action == "done" else "refused"), note[:4000]
        r.closed_at, r.closed_by = datetime.utcnow(), hr.id
    elif action == "note":
        if len(note) < 2:
            raise _err("note", "Write the note")
    else:
        raise HTTPException(404, "Unknown action")
    _step(r, hr, action, note)
    log_action(db, f"privacy_request_{action}", hr.id, {"request_id": r.id, "kind": r.kind}, request=request,
               resource_type="privacy_request", resource_id=r.id)
    db.commit()
    if action in ("done", "refuse") and r.employee_id:
        from app.services import notification_service
        notification_service.notify(db, r.employee_id, "Your privacy request",
                                    f"Your {r.kind} request is {r.status}: {note[:200]}", category="info",
                                    link="/privacy")
    return view(db, r)


def anonymise(db: Session, r: PrivacyRequest, hr: Employee, request=None) -> dict:
    from app.models.privacy import RetentionMark
    from app.services import privacy, retention
    if r.kind != "deletion":
        raise AppError(409, "Only a deletion request removes data", code="not_deletion")
    if r.status not in OPEN:
        raise AppError(409, f"This request is {r.status.replace('_', ' ')}", code="request_closed")
    emp = db.get(Employee, r.employee_id) if r.employee_id else None
    if emp is None:
        raise AppError(409, "This request is not about a person in the HRMS: handle it outside and close it",
                       code="no_person")
    if emp.is_active:
        raise AppError(409, "A current employee's data is needed for their job and pay: refuse or narrow the request",
                       code="still_employed")
    if emp.id in privacy.held_ids(db):
        raise AppError(409, "This person is on legal hold: nothing is removed until it is released", code="legal_hold")
    if db.query(RetentionMark.id).filter(RetentionMark.employee_id == emp.id,
                                         RetentionMark.kind == "anonymised").first():
        raise AppError(409, "This person's data was already removed", code="already_anonymised")
    counts = retention.anonymise(db, emp)
    db.add(RetentionMark(employee_id=emp.id, kind="anonymised", counts=counts))
    r.status, r.closed_at, r.closed_by = "done", datetime.utcnow(), hr.id
    r.outcome = f"Personal data removed (pay and statutory records kept as the law asks): {counts}"
    _step(r, hr, "anonymised", None)
    log_action(db, "privacy_request_anonymised", hr.id, {"request_id": r.id, "employee_id": emp.id, **counts},
               request=request, resource_type="privacy_request", resource_id=r.id)
    db.commit()
    return view(db, r)


def export_for(db: Session, r: PrivacyRequest, hr: Employee, request=None):
    from app.services import privacy
    if r.kind != "access":
        raise AppError(409, "Only an access request gets the data export", code="not_access")
    emp = db.get(Employee, r.employee_id) if r.employee_id else None
    if emp is None:
        raise AppError(409, "This request is not about a person in the HRMS", code="no_person")
    f, size, parts = privacy.build_export(db, emp)
    _step(r, hr, "exported", f"{len(parts)} parts")
    log_action(db, "privacy_request_exported", hr.id, {"request_id": r.id, "employee_id": emp.id, "bytes": size},
               request=request, resource_type="privacy_request", resource_id=r.id)
    db.commit()
    return f, size, emp


def run_daily(db: Session, today: date | None = None) -> int:
    """5 days before the due day and once overdue, the owner (else the HR who cover the person) is told, each once."""
    from app.models.workflow import ApprovalReminder
    from app.services import notification_service, org_scope
    today = today or date.today()
    done = {(x.item_id, x.level) for x in db.query(ApprovalReminder).filter(ApprovalReminder.kind == "privacy_due")}
    sent = 0
    for r in db.query(PrivacyRequest).filter(PrivacyRequest.status.in_(OPEN)).all():
        left = (due(r) - today).days
        level = 2 if left < 0 else 1 if left <= WARN_DAYS else None
        if level is None or (r.id, level) in done:
            continue
        if r.owner_id:
            to = [r.owner_id]
        else:
            emp = db.get(Employee, r.employee_id) if r.employee_id else None
            to = org_scope.hr_covering(db, emp) if emp is not None else \
                [e.id for e in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True)]  # noqa: E712
        title = "Privacy request overdue" if level == 2 else "Privacy request due soon"
        for pid in to:
            notification_service.notify(db, pid, title, f"{r.requester_name}: {r.kind}, due {due(r):%d %b %Y}.",
                                        category="approval", link=f"/privacy/admin?tab=requests&id={r.id}",
                                        commit=False)
        db.add(ApprovalReminder(kind="privacy_due", item_id=r.id, level=level))
        sent += 1
    db.commit()
    return sent


def purge_closed(db: Session, today: date | None = None) -> int:
    """Closed requests older than KEEP_YEARS are deleted (retention.run_daily)."""
    cut = datetime.combine((today or date.today()) - timedelta(days=KEEP_YEARS * 365), datetime.min.time())
    rows = db.query(PrivacyRequest).filter(PrivacyRequest.status.in_(("done", "refused")),
                                           PrivacyRequest.closed_at < cut).all()
    for r in rows:
        db.delete(r)
    return len(rows)


def open_count(db: Session) -> int:
    return db.query(PrivacyRequest.id).filter(PrivacyRequest.status.in_(OPEN)).count()


def inbox_items(db: Session, user: Employee) -> list[dict]:
    """HR: open privacy requests, the nearest due day first; overdue once past it."""
    from app.core.permissions import hr_area_allowed
    if user.role != "admin" or not hr_area_allowed(user, "privacy"):
        return []
    from app.services.inbox import _iso
    rows = (db.query(PrivacyRequest).filter(PrivacyRequest.status.in_(OPEN))
            .order_by(PrivacyRequest.due_on).limit(100).all())
    today = date.today()
    return [{"kind": "privacy_request", "id": r.id, "title": f"Privacy request: {r.requester_name}",
             "subtitle": f"{r.kind.capitalize()} · due {due(r):%d %b %Y}", "employee": None,
             "created_at": _iso(r.received_at), "overdue": due(r) < today,
             "link": f"/privacy/admin?tab=requests&id={r.id}", "actions": []} for r in rows]
