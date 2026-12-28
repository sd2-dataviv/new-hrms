"""
§78 C (ADR 0018): per-case HR access. A restriction narrows who in HR sees a discipline case, a grievance or a
confidential exit to named people; it never widens it. The parties by role (the person, the inquiry officer, the
appeal authority, who raised it, the person leaving) keep their access: each module checks those itself.

    handlers(db, kind, case)         who in HR sees the case without a restriction (the module's own rule)
    allowed(db, kind, id, hs)        of those, who still may: the named people; when none of them is active any
                                     more, the HR Heads among them (all of them when none is a Head): never orphaned
    may_see(db, kind, id, user)      False only when a restriction leaves this user out
    is_restricted / hidden_ids       for lists
    hidden_refs / about_hidden       for the audit views and the evidence pack
    view / save                      the Restrict Access card and its one change (set, change or lift, with a
                                     reason, audited); only someone the restriction allows changes it
"""
from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.case_access import KINDS, CaseRestriction
from app.models.employee import Employee

RESOURCE = {"discipline": "discipline_case", "grievance": "help_ticket", "exit": "exit"}   # their audit rows
MASKED = {"restricted": "Only the HR people named on this case see these details"}
MAX_PEOPLE = 50
_CACHE = "case_restrictions"


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _cache(db: Session) -> dict:
    return db.info.setdefault(_CACHE, {})


def _forget(db: Session) -> None:
    db.info.pop(_CACHE, None)


def _named(db: Session, kind: str) -> dict[int, list[int]]:
    """Restricted case id -> the named people; read once per session, forgotten when a restriction changes."""
    c = _cache(db)
    if kind not in c:
        c[kind] = {cid: [int(i) for i in (people or [])] for cid, people in
                   db.query(CaseRestriction.case_id, CaseRestriction.people).filter(CaseRestriction.kind == kind)}
    return c[kind]


def is_restricted(db: Session, kind: str, case_id: int) -> bool:
    return case_id in _named(db, kind)


def restriction(db: Session, kind: str, case_id: int) -> CaseRestriction | None:
    return db.query(CaseRestriction).filter(CaseRestriction.kind == kind, CaseRestriction.case_id == case_id).first()


# ─────────────────────────────────────────────────────────────── the kinds

def get_case(db: Session, kind: str, case_id: int):
    if kind == "discipline":
        from app.models.discipline import DisciplineCase as M
    elif kind == "grievance":
        from app.models.helpdesk import HelpTicket as M
    elif kind == "exit":
        from app.models.exit import ExitCase as M
    else:
        return None
    return db.query(M).execution_options(skip_scope=True).filter(M.id == case_id).first()


def handlers(db: Session, kind: str, case) -> set[int]:
    """Who in HR sees the case without a restriction: HR with Employment Relations covering the person (a discipline
    case), the grievance committee or Group HR Heads (a grievance), HR covering the person (an exit)."""
    if case is None:
        return set()
    if kind == "grievance":
        from app.services import helpdesk
        return set(helpdesk.grievance_ids(db)) - {case.employee_id} if case.category.confidential else set()
    emp = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == case.employee_id).first()
    if emp is None:
        return set()
    if kind == "discipline":
        from app.services import discipline
        return set(discipline.handler_ids(db, emp))
    from app.services import org_scope
    return set(org_scope.hr_covering(db, emp))


def restrictable(kind: str, case) -> bool:
    return kind == "discipline" or (kind == "grievance" and case.category.confidential) or (
        kind == "exit" and bool(case.confidential))


def _ref(kind: str, case) -> str:
    return getattr(case, "number", None) or f"{kind} {case.id}"


# ─────────────────────────────────────────────────────────────── who may see

def _live(db: Session, ids) -> dict[int, Employee]:
    """The active people among these ids, whatever the viewer's HR scope."""
    if not ids:
        return {}
    return {e.id: e for e in db.query(Employee).execution_options(skip_scope=True)
            .filter(Employee.id.in_(list(ids)), Employee.is_active == True)}  # noqa: E712


def _head(e: Employee | None) -> bool:
    from app.core.permissions import hr_role_of
    return e is not None and hr_role_of(e) == "full"


def allowed(db: Session, kind: str, case_id: int, hs=None) -> set[int]:
    """`hs`: the case's handlers(), when the caller has them."""
    if hs is None:
        hs = handlers(db, kind, get_case(db, kind, case_id))
    named = _named(db, kind).get(case_id)
    if named is None:
        return set(hs)
    live = _live(db, hs)
    keep = set(named) & set(live)
    if keep:
        return keep
    heads = {i for i, e in live.items() if _head(e)}
    return heads or set(live)


def may_see(db: Session, kind: str, case_id: int, user: Employee, hs=None) -> bool:
    return not is_restricted(db, kind, case_id) or user.id in allowed(db, kind, case_id, hs)


def hidden_ids(db: Session, kind: str, user: Employee | None) -> set[int]:
    """The restricted cases of a kind this user is left out of (no user: all of them)."""
    c = _cache(db)
    key = ("hidden", kind, user.id if user is not None else None)
    if key not in c:
        c[key] = {cid for cid in _named(db, kind) if user is None or user.id not in allowed(db, kind, cid)}
    return c[key]


def hidden_refs(db: Session, user: Employee | None) -> set[tuple[str, str]]:
    """The same, as audit rows name them: (resource type, id); with the letters of those cases and an exit's F&F,
    also by the file in an export's path."""
    from app.services import discipline, exit_extras
    refs = {(RESOURCE[k], str(i)) for k in KINDS for i in hidden_ids(db, k, user)}
    for d in (*discipline.hidden_letters(db, user), *exit_extras.hidden_letters(db, user)):
        refs |= {("document", str(d.id)), ("file", d.filename)}
    for i in exit_extras.hidden_settlements(db, user):
        refs |= {("final_settlement", str(i)), ("file", f"/api/compliance/settlements/{i}.xlsx")}
    return refs


def about_hidden(row, refs) -> bool:
    """Is this audit row about one of hidden_refs: its resource, or the file its path ends in."""
    path = str(row.details.get("path") or "") if isinstance(row.details, dict) else ""
    return bool(refs & {(row.resource_type, row.resource_id), ("file", path), ("file", path.rsplit("/", 1)[-1])})


# ─────────────────────────────────────────────────────────────── the card

def _gate(db: Session, kind: str, case_id: int, user: Employee, request=None):
    """The case and its handlers, for someone the restriction allows (anyone else: 404)."""
    case = get_case(db, kind, case_id) if kind in KINDS else None
    if case is None or (kind == "grievance" and not case.category.confidential):
        raise HTTPException(404, "Case not found")
    if user.role == "admin" and kind != "grievance" and request is not None:
        from app.core.dependencies import custom_role_guard
        custom_role_guard(request, user, db)
    hs = handlers(db, kind, case)
    if user.id not in allowed(db, kind, case.id, hs):
        raise HTTPException(404, "Case not found")
    return case, hs


def view(db: Session, kind: str, case_id: int, user: Employee, request=None) -> dict:
    case, hs = _gate(db, kind, case_id, user, request)
    return _view(db, kind, case, user, hs)


def _view(db: Session, kind: str, case, user: Employee, hs) -> dict:
    from app.core.permissions import hr_role_of
    r = restriction(db, kind, case.id)
    named = [int(i) for i in (r.people or [])] if r else []
    live = _live(db, hs)
    ids = set(hs) | set(named) | ({r.created_by, r.updated_by} - {None} if r else set())
    people = {e.id: e for e in db.query(Employee).execution_options(skip_scope=True).filter(Employee.id.in_(ids or [-1]))}

    def one(i: int) -> dict:
        e = people.get(i)
        return {"id": i, "name": e.name if e else f"#{i}", "head": _head(e), "active": i in live, "me": i == user.id}
    by = people.get(r.updated_by or r.created_by) if r else None
    ok = restrictable(kind, case)
    return {"kind": kind, "case_id": case.id, "restricted": r is not None, "restrictable": ok,
            "reason": r.reason if r else None, "people": [one(i) for i in named],
            "by": by.name if by else None, "at": (r.updated_at or r.created_at).isoformat() + "Z" if r else None,
            "candidates": [one(i) for i in sorted(live, key=lambda i: (live[i].name or "").lower())],
            "needs_head": any(_head(e) for e in live.values()),
            "can_change": ok and hr_role_of(user) != "auditor"}


def save(db: Session, kind: str, case_id: int, user: Employee, restricted: bool, people, reason: str | None,
         request=None) -> dict:
    """Restrict the case to named people (themselves and an HR Head among them), change the list, or lift it."""
    from app.services.audit_service import log_action
    case, hs = _gate(db, kind, case_id, user, request)
    if not restrictable(kind, case):
        raise HTTPException(409, "Only a confidential exit can be restricted")
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise _err("reason", "Say why (at least 5 characters)")
    if len(reason) > 500:
        raise _err("reason", "At most 500 characters")
    r = restriction(db, kind, case.id)
    before = sorted(int(i) for i in (r.people or [])) if r else []
    if not restricted:
        if r is None:
            raise HTTPException(409, "This case is not restricted")
        db.delete(r)
        db.commit()
        _forget(db)
        log_action(db, "case_access_lifted", user.id, {"kind": kind, "case": _ref(kind, case), "people": before,
                                                       "reason": reason},
                   request=request, resource_type=RESOURCE[kind], resource_id=case.id)
        return _view(db, kind, case, user, hs)
    ids: list[int] = []
    for x in people or []:
        if isinstance(x, bool) or not str(x).isdigit():
            raise _err("people", "Pick people from the list")
        if int(x) not in ids:
            ids.append(int(x))
    live = _live(db, hs)
    if not ids:
        raise _err("people", "Name the HR people who may see this case")
    if len(ids) > MAX_PEOPLE:
        raise _err("people", f"At most {MAX_PEOPLE} people")
    if any(i not in live for i in ids):
        raise _err("people", "Only active people who can see this case may be named")
    if user.id not in ids:
        raise _err("people", "Keep yourself on the list")
    heads = {i for i, e in live.items() if _head(e)}
    if heads and not heads & set(ids):
        raise _err("people", "Name at least one HR Head (Full HR), so approvals still work")
    action = "case_access_restricted" if r is None else "case_access_changed"
    if r is None:
        r = CaseRestriction(kind=kind, case_id=case.id, created_by=user.id)
        db.add(r)
    r.people, r.reason, r.updated_by, r.updated_at = sorted(ids), reason, user.id, datetime.utcnow()
    if kind == "grievance" and case.assignee_id and case.assignee_id not in ids:
        from app.models.helpdesk import HelpMessage                # the assignee must still see it
        gone = live.get(case.assignee_id)
        db.add(HelpMessage(ticket_id=case.id, author_id=user.id, kind="note",
                           body=f"Unassigned: {gone.name if gone else 'the assignee'} is not on the restricted list"))
        case.assignee_id = None
    try:
        db.commit()
    except IntegrityError:                                         # restricted by someone else at the same moment
        db.rollback()
        raise HTTPException(409, "Someone changed who sees this case just now: reload and try again") from None
    _forget(db)
    log_action(db, action, user.id, {"kind": kind, "case": _ref(kind, case), "people": sorted(ids), "before": before,
                                     "reason": reason},
               request=request, resource_type=RESOURCE[kind], resource_id=case.id)
    return _view(db, kind, case, user, hs)
