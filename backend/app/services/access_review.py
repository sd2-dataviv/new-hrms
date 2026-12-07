"""
Roadmap 34 K: the quarterly access review (SOC 2 CC6.2 / CC6.3, ISO 27001 A.5.18).

  start(db, hr)                  Group full HR starts one; every active person becomes an item. Their manager confirms
                                 them; HR accounts and people without a manager who can sign in go to HR
  decide(db, user, item, ...)    keep, or remove: the change runs through the employee edit (PUT /employees/{id}),
                                 the same checks and job history, and is audit-logged
  close(db, hr, review)          signed: a snapshot of who decided what and when, its SHA-256 and an HMAC
  verify(review)                 the stored snapshot still matches its hash and signature
  export_xlsx / export_pdf       the result for the auditor (the PDF carries the company seal when it can)
  inbox_items / run_daily        inbox rows; reminders 3 days before the due day, on it, and every 3 days after
"""
import hashlib
import hmac
import json
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.permissions import HR_ROLE_LABELS, hr_area_allowed, hr_role_of
from app.models.access_review import CHANGES, DECISIONS, AccessReview, AccessReviewItem
from app.models.employee import Employee
from app.services.audit_service import AUTHZ_DENIED, log_action, log_failure

DUE_DAYS = 14
QUARTER_DAYS = 92
CHANGE_LABELS = {"deactivate": "Turn off sign-in (deactivate)", "role_employee": "Make an employee (no team / HR access)",
                 "role_manager": "Make a manager (no HR access)", "hr_assistant": "HR assistant only",
                 "hr_payroll": "Payroll officer only", "hr_auditor": "Auditor (read only)"}
ROLE_LABELS = {"admin": "HR", "manager": "Manager", "employee": "Employee"}

# The reviewer's reminder, in their language
NOTE = {
    "en": ("Access review: check your team", "{n} people: confirm or remove their access by {day}."),
    "hi": ("एक्सेस जाँच: अपनी टीम देखें", "{n} लोग: {day} तक उनकी एक्सेस रखें या हटाएँ।"),
    "ar": ("مراجعة الصلاحيات: راجع فريقك", "{n} أشخاص: أكّد صلاحياتهم أو أزلها قبل {day}."),
    "mr": ("ॲक्सेस तपासणी: तुमची टीम पाहा", "{n} लोक: {day} पर्यंत त्यांचा ॲक्सेस ठेवा किंवा काढा."),
    "ta": ("அணுகல் சரிபார்ப்பு: உங்கள் குழுவைப் பாருங்கள்", "{n} பேர்: {day} க்குள் அவர்களின் அணுகலை வைக்கவும் அல்லது நீக்கவும்."),
    "te": ("యాక్సెస్ తనిఖీ: మీ టీమ్‌ను చూడండి", "{n} మంది: {day} లోపు వారి యాక్సెస్ ఉంచండి లేదా తీసివేయండి."),
    "kn": ("ಪ್ರವೇಶ ಪರಿಶೀಲನೆ: ನಿಮ್ಮ ತಂಡ ನೋಡಿ", "{n} ಜನ: {day} ಒಳಗೆ ಅವರ ಪ್ರವೇಶ ಇಡಿ ಅಥವಾ ತೆಗೆಯಿರಿ."),
    "bn": ("অ্যাক্সেস যাচাই: আপনার টিম দেখুন", "{n} জন: {day}-এর মধ্যে তাদের অ্যাক্সেস রাখুন বা সরান।"),
    "ml": ("ആക്സസ് പരിശോധന: നിങ്ങളുടെ ടീം നോക്കുക", "{n} പേർ: {day} നകം അവരുടെ ആക്സസ് നിലനിർത്തുക അല്ലെങ്കിൽ നീക്കുക."),
    "ur": ("رسائی کی جانچ: اپنی ٹیم دیکھیں", "{n} لوگ: {day} تک ان کی رسائی رکھیں یا ہٹائیں۔"),
}


def _now() -> datetime:
    return datetime.utcnow()


def _iso(d) -> str | None:
    if d is None:
        return None
    return d.isoformat() + ("Z" if isinstance(d, datetime) else "")


def _q(db: Session, model):
    return db.query(model).execution_options(skip_scope=True)


# ─────────────────────────────────────────────────────────────── who may do what

def is_full_group_hr(db: Session, user: Employee) -> bool:
    from app.services import org_scope
    return user.role == "admin" and hr_area_allowed(user, "hr_roles") and org_scope.is_group_hr(db, user)


def _ensure_full_group_hr(db: Session, user: Employee, request=None) -> None:
    from app.core.dependencies import ensure_may_manage_hr_access
    ensure_may_manage_hr_access(user, db, request, reason="access_review")


def _deny(db: Session, user: Employee, item: AccessReviewItem, request, detail: str):
    log_failure(db, AUTHZ_DENIED, user.id, request=request, resource_type="access_review_item", resource_id=item.id,
                details={"reason": "access_review", "path": request.url.path if request else None})
    raise HTTPException(403, detail)


def may_decide(db: Session, user: Employee, item: AccessReviewItem, request=None) -> None:
    if item.reviewer_kind == "manager" and item.reviewer_id == user.id:
        return
    if not is_full_group_hr(db, user):
        _deny(db, user, item, request, "Only this person's manager or full Group HR confirms their access")
    if item.employee_id == user.id:
        other = (_q(db, Employee).filter(Employee.role == "admin", Employee.is_active == True,  # noqa: E712
                                         Employee.id != user.id).all())
        if any(is_full_group_hr(db, e) for e in other):
            _deny(db, user, item, request, "Another HR person confirms your own access")


def allowed_changes(emp: Employee | None, for_hr: bool) -> list[str]:
    """The removals that fit this person's access now (a manager: only switch off or lower to employee)."""
    if emp is None or not emp.is_active:
        return []
    if emp.role == "employee":
        return ["deactivate"]
    if emp.role == "manager":
        return ["deactivate", "role_employee"]
    if not for_hr:
        return []
    cur = hr_role_of(emp)
    return ["deactivate", "role_employee", "role_manager"] + [f"hr_{r}" for r in ("assistant", "payroll", "auditor")
                                                               if r != cur]


# ─────────────────────────────────────────────────────────────── facts about people

def last_sign_ins(db: Session, ids: list[int] | None = None) -> dict[int, datetime]:
    from app.models.security import LoginEvent
    q = (_q(db, LoginEvent).with_entities(LoginEvent.employee_id, func.max(LoginEvent.at))
         .filter(LoginEvent.ok == True, LoginEvent.employee_id.isnot(None)))  # noqa: E712
    if ids is not None:
        q = q.filter(LoginEvent.employee_id.in_(ids or [-1]))
    return {eid: at for eid, at in q.group_by(LoginEvent.employee_id)}


def two_step_map(db: Session) -> dict[int, list[str]]:
    """Who has two-step sign-in on, and which ways (app / code). Never the secrets."""
    from app.models.security import AccountSecurity
    out = {}
    for r in _q(db, AccountSecurity):
        ways = (["app"] if r.mfa_secret and r.mfa_enabled_at else []) + (["code"] if r.code_mfa_at else [])
        if ways:
            out[r.employee_id] = ways
    return out


def hr_scope_labels(db: Session) -> dict[int, str]:
    """HR accounts limited to some entities: their names (the rest are Group HR)."""
    from app.models.org import Division, HRScope, LegalEntity
    ents = {e.id: e.name for e in _q(db, LegalEntity)}
    divs = {d.id: d.name for d in _q(db, Division)}
    out: dict[int, list[str]] = {}
    for s in _q(db, HRScope):
        out.setdefault(s.employee_id, []).append(
            f"{ents.get(s.entity_id, '?')}" + (f" / {divs.get(s.division_id, '?')}" if s.division_id else ""))
    return {k: ", ".join(sorted(v)) for k, v in out.items()}


def _reviewer(emp: Employee, by_id: dict[int, Employee]) -> tuple[str, int | None]:
    if emp.role == "admin":
        return "hr", None
    m = by_id.get(emp.reporting_manager_id) if emp.reporting_manager_id else None
    if (m is not None and m.id != emp.id and m.is_active and m.role in ("manager", "admin")
            and (m.role == "admin" or not settings.hr_only)):
        return "manager", m.id
    return "hr", None


# ─────────────────────────────────────────────────────────────── start / decide / close

def open_review(db: Session) -> AccessReview | None:
    return db.query(AccessReview).filter(AccessReview.status == "open").order_by(AccessReview.id.desc()).first()


def start(db: Session, hr: Employee, name: str | None = None, due_on: date | None = None, request=None) -> AccessReview:
    _ensure_full_group_hr(db, hr, request)
    if open_review(db) is not None:
        raise HTTPException(409, "An access review is already open: finish or cancel it first")
    today = date.today()
    due = due_on or today + timedelta(days=DUE_DAYS)
    if due < today or due > today + timedelta(days=90):
        raise HTTPException(422, [{"loc": ["body", "due_on"], "type": "value_error",
                                   "msg": "A due day from today to 90 days ahead"}])
    name = (name or "").strip() or f"Access review {today.year} Q{(today.month - 1) // 3 + 1}"
    people = _q(db, Employee).filter(Employee.is_active == True).order_by(Employee.name).all()  # noqa: E712
    by_id = {e.id: e for e in people}
    signed_in = last_sign_ins(db)
    ways = two_step_map(db)
    scopes = hr_scope_labels(db)
    r = AccessReview(name=name[:120], status="open", started_by=hr.id, started_at=_now(), due_on=due)
    db.add(r)
    db.flush()
    for e in people:
        kind, rid = _reviewer(e, by_id)
        scope = (scopes.get(e.id, "Group HR") if e.role == "admin" else e.department) or None
        db.add(AccessReviewItem(review_id=r.id, employee_id=e.id, name=e.name, email=e.email, role=e.role,
                                hr_role=hr_role_of(e), hr_role_name=_custom_name(e), scope=(scope or "")[:200] or None,
                                two_step=e.id in ways,
                                last_sign_in=signed_in.get(e.id), reviewer_kind=kind, reviewer_id=rid))
    db.commit()
    db.refresh(r)
    sent = _remind(db, r, today)
    log_action(db, "access_review_started", hr.id, {"review_id": r.id, "name": r.name, "people": len(people),
                                                     "due_on": due.isoformat(), "reviewers_told": sent},
               request=request, resource_type="access_review", resource_id=r.id)
    return r


def _custom_name(e: Employee) -> str | None:
    """28 K: the name of a custom HR role, kept with the review item."""
    from app.core.permissions import custom_role_of
    r = custom_role_of(e)
    return r.name[:80] if r is not None else None


def _hr_label(hr_role: str | None, name: str | None) -> str:
    if not hr_role:
        return ""
    return (name or "Custom role") if hr_role == "custom" else HR_ROLE_LABELS.get(hr_role, "")


def _apply(db: Session, authority: Employee, emp: Employee, change: str) -> None:
    """The removal through the employee edit itself (its HR-access checks, job history and webhooks)."""
    from app.routers.employees import update_employee
    from app.schemas.employee import EmployeeUpdate
    fields = {"deactivate": {"is_active": False}, "role_employee": {"role": "employee"},
              "role_manager": {"role": "manager"}, "hr_assistant": {"hr_role": "assistant"},
              "hr_payroll": {"hr_role": "payroll"}, "hr_auditor": {"hr_role": "auditor"}}[change]
    update_employee(emp.id, EmployeeUpdate(**fields), db=db, current_user=authority, if_match=None)
    if change == "deactivate":
        from app.routers.auth import revoke_all_sessions
        revoke_all_sessions(db, emp.id)
        db.commit()


def _authority(db: Session, user: Employee, review: AccessReview) -> Employee:
    """HR changes access with their own rights; a manager's removal is made under the review's starter (Group HR)."""
    if user.role == "admin":
        return user
    starter = _q(db, Employee).filter(Employee.id == review.started_by).first() if review.started_by else None
    if starter is None or not starter.is_active or not is_full_group_hr(db, starter):
        raise HTTPException(409, "The HR person who started this review no longer has full HR access: ask HR")
    return starter


def decide(db: Session, user: Employee, item: AccessReviewItem, decision: str, change: str | None = None,
           note: str | None = None, request=None) -> AccessReviewItem:
    review = db.get(AccessReview, item.review_id)
    if review is None or review.status != "open":
        raise HTTPException(409, "This review is closed")
    may_decide(db, user, item, request)
    if item.applied_at is not None:
        raise HTTPException(409, "This person's access was already removed in this review")
    if decision not in DECISIONS:
        raise HTTPException(422, "Choose keep or remove")
    note = (note or "").strip()[:300] or None
    emp = _q(db, Employee).filter(Employee.id == item.employee_id).first() if item.employee_id else None
    details = {"review_id": review.id, "employee": item.email or item.name, "reviewer": item.reviewer_kind}
    if decision == "remove":
        if change not in CHANGES or change not in allowed_changes(emp, user.role == "admin"):
            raise HTTPException(422, "That change doesn't fit this person's access")
        if emp.id == user.id:
            raise HTTPException(400, "You can't remove your own access")
        before = {"role": emp.role, "hr_role": hr_role_of(emp), "is_active": bool(emp.is_active)}
        _apply(db, _authority(db, user, review), emp, change)
        db.refresh(emp)
        details.update(change=change, before=before,
                       after={"role": emp.role, "hr_role": hr_role_of(emp), "is_active": bool(emp.is_active)})
        item.applied_at = _now()
    else:
        change = None
    item.decision, item.change, item.note = decision, change, note
    item.decided_by, item.decided_at = user.id, _now()
    db.commit()
    log_action(db, "access_review_removed" if decision == "remove" else "access_review_kept", user.id,
               {**details, **({"note": note} if note else {})}, request=request, resource_type="employee",
               resource_id=item.employee_id)
    return item


def cancel(db: Session, hr: Employee, review: AccessReview, request=None) -> AccessReview:
    _ensure_full_group_hr(db, hr, request)
    if review.status != "open":
        raise HTTPException(409, "Only an open review can be cancelled")
    review.status, review.closed_by, review.closed_at = "cancelled", hr.id, _now()
    db.commit()
    log_action(db, "access_review_cancelled", hr.id, {"review_id": review.id}, request=request,
               resource_type="access_review", resource_id=review.id)
    return review


def _key() -> bytes:
    return hashlib.sha256(("hrms-access-review:" + settings.SECRET_KEY).encode()).digest()


def _canonical(snapshot: dict) -> bytes:
    return json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _names(db: Session, ids) -> dict[int, Employee]:
    ids = sorted({i for i in ids if i})
    return {e.id: e for e in _q(db, Employee).filter(Employee.id.in_(ids or [-1]))}


def snapshot(db: Session, review: AccessReview, closed_by: Employee, closed_at: datetime) -> dict:
    items = _q(db, AccessReviewItem).filter(AccessReviewItem.review_id == review.id).order_by(AccessReviewItem.id).all()
    who = _names(db, [review.started_by] + [i.reviewer_id for i in items] + [i.decided_by for i in items])
    person = lambda i: {"name": who[i].name, "email": who[i].email} if i in who else None  # noqa: E731
    rows = [{"item_id": i.id, "employee_id": i.employee_id, "name": i.name, "email": i.email, "role": i.role,
             "hr_role": i.hr_role, "scope": i.scope, "two_step": bool(i.two_step), "last_sign_in": _iso(i.last_sign_in),
             "reviewer": "HR" if i.reviewer_kind == "hr" else (who[i.reviewer_id].name if i.reviewer_id in who else None),
             "decision": i.decision or "not_decided", "change": i.change, "note": i.note,
             "decided_by": person(i.decided_by), "decided_at": _iso(i.decided_at), "applied_at": _iso(i.applied_at)}
            for i in items]
    return {"review": {"id": review.id, "name": review.name, "started_by": person(review.started_by),
                       "started_at": _iso(review.started_at), "due_on": review.due_on.isoformat(),
                       "signed_by": {"name": closed_by.name, "email": closed_by.email}, "signed_at": _iso(closed_at)},
            "totals": {"people": len(rows), "kept": sum(r["decision"] == "keep" for r in rows),
                       "removed": sum(r["decision"] == "remove" for r in rows),
                       "not_decided": sum(r["decision"] == "not_decided" for r in rows)},
            "items": rows}


def close(db: Session, hr: Employee, review: AccessReview, force: bool = False, request=None) -> AccessReview:
    """Sign the review off. Undecided people stop it unless `force` (they are kept as "not decided")."""
    _ensure_full_group_hr(db, hr, request)
    if review.status != "open":
        raise HTTPException(409, "This review is not open")
    left = _q(db, AccessReviewItem).filter(AccessReviewItem.review_id == review.id,
                                           AccessReviewItem.decision.is_(None)).count()
    if left and not force:
        raise HTTPException(409, f"{left} people still need a decision (or sign off with them as not decided)")
    at = _now()
    snap = snapshot(db, review, hr, at)
    sha = hashlib.sha256(_canonical(snap)).hexdigest()
    review.result, review.result_sha256 = snap, sha
    review.signature = hmac.new(_key(), sha.encode(), hashlib.sha256).hexdigest()
    review.status, review.closed_by, review.closed_at = "closed", hr.id, at
    db.commit()
    log_action(db, "access_review_signed", hr.id, {"review_id": review.id, "sha256": sha, **snap["totals"]},
               request=request, resource_type="access_review", resource_id=review.id)
    return review


def verify(review: AccessReview) -> dict:
    if review.status != "closed" or not review.result:
        return {"signed": False, "intact": None}
    sha = hashlib.sha256(_canonical(review.result)).hexdigest()
    sig = hmac.new(_key(), sha.encode(), hashlib.sha256).hexdigest()
    return {"signed": True, "sha256": review.result_sha256,
            "intact": sha == review.result_sha256 and hmac.compare_digest(sig, review.signature or "")}


# ─────────────────────────────────────────────────────────────── views

def counts(db: Session, review_ids: list[int]) -> dict[int, dict]:
    out = {rid: {"total": 0, "decided": 0, "kept": 0, "removed": 0, "pending": 0, "pending_hr": 0,
                 "pending_managers": 0} for rid in review_ids}
    for i in _q(db, AccessReviewItem).filter(AccessReviewItem.review_id.in_(review_ids or [-1])):
        c = out[i.review_id]
        c["total"] += 1
        if i.decision is None:
            c["pending"] += 1
            c["pending_hr" if i.reviewer_kind == "hr" else "pending_managers"] += 1
        else:
            c["decided"] += 1
            c["kept" if i.decision == "keep" else "removed"] += 1
    return out


def review_view(db: Session, r: AccessReview, c: dict | None = None) -> dict:
    who = _names(db, [r.started_by, r.closed_by])
    return {"id": r.id, "name": r.name, "status": r.status, "due_on": r.due_on.isoformat(),
            "overdue": r.status == "open" and r.due_on < date.today(),
            "started_by": who[r.started_by].name if r.started_by in who else None, "started_at": _iso(r.started_at),
            "closed_by": who[r.closed_by].name if r.closed_by in who else None, "closed_at": _iso(r.closed_at),
            "sha256": r.result_sha256, "counts": c if c is not None else counts(db, [r.id])[r.id]}


def item_view(i: AccessReviewItem, names: dict[int, Employee], emp: Employee | None = None,
              for_hr: bool = False) -> dict:
    return {"id": i.id, "review_id": i.review_id, "employee_id": i.employee_id, "name": i.name, "email": i.email,
            "role": i.role, "role_label": ROLE_LABELS.get(i.role, i.role), "hr_role": i.hr_role,
            "hr_role_label": _hr_label(i.hr_role, i.hr_role_name) or None, "scope": i.scope,
            "hr_role_name": i.hr_role_name,
            "two_step": bool(i.two_step), "last_sign_in": _iso(i.last_sign_in), "reviewer_kind": i.reviewer_kind,
            "reviewer": names[i.reviewer_id].name if i.reviewer_id in names else None,
            "decision": i.decision, "change": i.change, "change_label": CHANGE_LABELS.get(i.change),
            "note": i.note, "decided_by": names[i.decided_by].name if i.decided_by in names else None,
            "decided_at": _iso(i.decided_at), "applied_at": _iso(i.applied_at),
            "still_active": bool(emp.is_active) if emp is not None else False,
            "changes": allowed_changes(emp, for_hr) if i.applied_at is None else []}


def items_view(db: Session, items: list[AccessReviewItem], for_hr: bool) -> list[dict]:
    names = _names(db, [i.reviewer_id for i in items] + [i.decided_by for i in items])
    emps = _names(db, [i.employee_id for i in items])
    return [item_view(i, names, emps.get(i.employee_id), for_hr) for i in items]


def my_items(db: Session, user: Employee) -> dict:
    """The open review's people this person confirms as their manager."""
    r = open_review(db)
    if r is None:
        return {"review": None, "items": []}
    items = (_q(db, AccessReviewItem).filter(AccessReviewItem.review_id == r.id,
                                             AccessReviewItem.reviewer_kind == "manager",
                                             AccessReviewItem.reviewer_id == user.id)
             .order_by(AccessReviewItem.decision.isnot(None), AccessReviewItem.name).all())
    view = review_view(db, r)
    return {"review": {k: view[k] for k in ("id", "name", "due_on", "overdue")}, "items": items_view(db, items, False)}


# ─────────────────────────────────────────────────────────────── inbox and reminders

def inbox_items(db: Session, user: Employee) -> list[dict]:
    out = []
    r = open_review(db)
    if r is not None:
        mine = (_q(db, AccessReviewItem).filter(AccessReviewItem.review_id == r.id,
                                                AccessReviewItem.reviewer_kind == "manager",
                                                AccessReviewItem.reviewer_id == user.id,
                                                AccessReviewItem.decision.is_(None)).count())
        if mine:
            out.append({"kind": "access_review", "id": f"access-review-{r.id}",
                        "title": f"Access review: {mine} {'person' if mine == 1 else 'people'} in your team to confirm",
                        "subtitle": f"due {r.due_on:%d %b}", "employee": None, "created_at": _iso(r.started_at),
                        "overdue": r.due_on < date.today(), "link": "/access-review", "actions": []})
    if user.role != "admin" or not is_full_group_hr(db, user):
        return out
    if r is not None:
        hr_left = (_q(db, AccessReviewItem).filter(AccessReviewItem.review_id == r.id,
                                                   AccessReviewItem.reviewer_kind == "hr",
                                                   AccessReviewItem.decision.is_(None)).count())
        if hr_left:
            out.append({"kind": "access_review_hr", "id": f"access-review-hr-{r.id}",
                        "title": f"Access review: {hr_left} HR or unmanaged {'account' if hr_left == 1 else 'accounts'} to confirm",
                        "subtitle": f"{r.name} · due {r.due_on:%d %b}", "employee": None,
                        "created_at": _iso(r.started_at), "overdue": r.due_on < date.today(),
                        "link": "/access-review", "actions": []})
    else:
        last = db.query(func.max(AccessReview.started_at)).filter(AccessReview.status != "cancelled").scalar()
        if last is None or _now() - last > timedelta(days=QUARTER_DAYS):
            out.append({"kind": "access_review_due", "id": "access-review-due", "title": "Quarterly access review due",
                        "subtitle": "Start one: managers and HR confirm who keeps access" if last is None
                                    else f"The last one started {last:%d %b %Y}",
                        "employee": None, "created_at": _iso(last), "overdue": last is not None,
                        "link": "/access-review", "actions": []})
    return out


def _remind(db: Session, r: AccessReview, today: date) -> int:
    from app.services.notification_service import notify
    pending = (_q(db, AccessReviewItem).filter(AccessReviewItem.review_id == r.id,
                                               AccessReviewItem.decision.is_(None)).all())
    per: dict[int, int] = {}
    hr_left = 0
    for i in pending:
        if i.reviewer_kind == "manager" and i.reviewer_id:
            per[i.reviewer_id] = per.get(i.reviewer_id, 0) + 1
        else:
            hr_left += 1
    if hr_left:
        for e in _q(db, Employee).filter(Employee.role == "admin", Employee.is_active == True):  # noqa: E712
            if is_full_group_hr(db, e):
                per.setdefault(e.id, 0)
                per[e.id] += hr_left
    people = _names(db, per)
    for eid, n in per.items():
        lang = (people[eid].language if eid in people else None) or "en"
        title, text = NOTE.get(lang, NOTE["en"])
        notify(db, eid, title, text.format(n=n, day=r.due_on.isoformat()), category="security", link="/access-review",
               commit=False)
    r.last_reminder_on = today
    db.commit()
    return len(per)


def run_daily(db: Session, today: date | None = None) -> dict:
    """Reminders for the open review: 3 days before the due day, on it, then every 3 days. Once a day at most."""
    today = today or date.today()
    r = open_review(db)
    if r is None or r.last_reminder_on == today:
        return {"reminded": 0}
    days_left = (r.due_on - today).days
    if days_left in (3, 0) or (days_left < 0 and (-days_left) % 3 == 0):
        return {"reminded": _remind(db, r, today)}
    return {"reminded": 0}


# ─────────────────────────────────────────────────────────────── exports

def _rows_for_export(db: Session, review: AccessReview) -> tuple[dict, list[dict]]:
    if review.status == "closed" and review.result:
        return review.result, review.result["items"]
    hr = _names(db, [review.closed_by or review.started_by]).get(review.closed_by or review.started_by)
    snap = snapshot(db, review, hr or Employee(name="-", email=None), review.closed_at or _now())
    snap["review"]["signed_by"], snap["review"]["signed_at"] = None, None
    return snap, snap["items"]


HEADERS = ["Name", "Email", "Role", "HR access", "Scope / department", "Two-step", "Last sign-in", "Confirmed by",
           "Decision", "Change made", "Note", "Decided by", "Decided at (UTC)", "Applied at (UTC)"]


def _row(x: dict) -> list:
    return [x["name"], x["email"] or "", ROLE_LABELS.get(x["role"], x["role"]),
            _hr_label(x["hr_role"], x.get("hr_role_name")), x["scope"] or "",
            "yes" if x["two_step"] else "no", (x["last_sign_in"] or "")[:16].replace("T", " "), x["reviewer"] or "",
            {"keep": "Keep", "remove": "Removed", "not_decided": "Not decided"}.get(x["decision"], x["decision"]),
            CHANGE_LABELS.get(x["change"], "") if x["change"] else "", x["note"] or "",
            (x["decided_by"] or {}).get("name", ""), (x["decided_at"] or "")[:16].replace("T", " "),
            (x["applied_at"] or "")[:16].replace("T", " ")]


def _summary(review: AccessReview, snap: dict) -> list[list]:
    rv, tot = snap["review"], snap["totals"]
    return [["Review", rv["name"]], ["Status", review.status], ["Started by", (rv["started_by"] or {}).get("name", "")],
            ["Started at (UTC)", (rv["started_at"] or "")[:16].replace("T", " ")], ["Due on", rv["due_on"]],
            ["Signed off by", (rv.get("signed_by") or {}).get("name", "") if rv.get("signed_by") else "not signed yet"],
            ["Signed at (UTC)", (rv.get("signed_at") or "")[:16].replace("T", " ")],
            ["People", tot["people"]], ["Kept", tot["kept"]], ["Removed", tot["removed"]],
            ["Not decided", tot["not_decided"]], ["SHA-256 of the signed result", review.result_sha256 or ""]]


def export_xlsx(db: Session, review: AccessReview) -> bytes:
    from app.services.excel import Book
    snap, rows = _rows_for_export(db, review)
    b = Book()
    b.sheet("Summary", ["Item", "Value"], _summary(review, snap))
    b.sheet("Decisions", HEADERS, [_row(x) for x in rows])
    return b.bytes()


_SCRIPTS = ((0x0600, 0x06FF, "NotoNaskhArabic"), (0x0900, 0x097F, "NotoSansDevanagari"),
            (0x0980, 0x09FF, "NotoSansBengali"), (0x0B80, 0x0BFF, "NotoSansTamil"), (0x0C00, 0x0C7F, "NotoSansTelugu"),
            (0x0C80, 0x0CFF, "NotoSansKannada"), (0x0D00, 0x0D7F, "NotoSansMalayalam"))


def _font_for(text: str) -> str:
    for ch in str(text):
        for lo, hi, name in _SCRIPTS:
            if lo <= ord(ch) <= hi:
                return name
    return "vera"


def export_pdf(db: Session, review: AccessReview) -> bytes:
    """The result as a PDF (English), with the company's digital seal when one can be made."""
    import os

    from fpdf import FPDF

    from app.services.payslip_pdf import FONT_DIR, _vera
    snap, rows = _rows_for_export(db, review)
    pdf = FPDF(orientation="L", format="A4")
    regular, bold = _vera()
    pdf.add_font("vera", "", regular)
    pdf.add_font("vera", "B", bold)
    for _lo, _hi, name in _SCRIPTS:
        pdf.add_font(name, "", os.path.join(FONT_DIR, f"{name}-Regular.ttf"))
    pdf.set_text_shaping(use_shaping_engine=True)
    pdf.set_auto_page_break(True, margin=14)
    pdf.add_page()

    def cell(w, h, text, bold_=False, size=8, **kw):
        text = str(text if text is not None else "")
        f = _font_for(text)
        pdf.set_font(f, "B" if bold_ and f == "vera" else "", size)
        pdf.cell(w, h, text, **kw)

    cell(0, 9, f"Access review: {snap['review']['name']}", bold_=True, size=14, new_x="LMARGIN", new_y="NEXT")
    for k, v in _summary(review, snap):
        cell(60, 5.5, k, bold_=True)
        cell(0, 5.5, v, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    cols = [("Name", 38), ("Email", 50), ("Role", 18), ("HR access", 26), ("Two-step", 15), ("Last sign-in", 26),
            ("Confirmed by", 30), ("Decision", 20), ("Change made", 42), ("Decided at", 0)]
    for title, w in cols:
        cell(w, 6, title, bold_=True, border="B")
    pdf.ln()
    for x in rows:
        r = _row(x)
        vals = [r[0], r[1], r[2], r[3], r[5], r[6], r[7], r[8], r[9], r[12]]
        for (_t, w), v in zip(cols, vals):
            cell(w, 5.5, str(v)[:60] if w == 0 else str(v)[: max(4, int(w / 1.6))], border="B")
        pdf.ln()
    pdf.ln(4)
    cell(0, 5, "Generated by the HRMS. The signed result's SHA-256 is recorded in the audit log "
               "(action access_review_signed).", size=7, new_x="LMARGIN", new_y="NEXT")
    out = bytes(pdf.output())
    try:
        from app.services import org_scope, pdf_seal
        out = pdf_seal.seal_pdf(db, org_scope.default_entity(db), out, f"Access review {review.id}")
    except Exception:  # noqa: BLE001  a PDF without the seal is still the record
        db.rollback()
    return out
