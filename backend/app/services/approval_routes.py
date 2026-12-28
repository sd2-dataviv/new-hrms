"""
§78 A: approval routes (ADR 0017). HR designs who approves leave (WFH and short leave are leave types), overtime,
attendance corrections and expense claims. A request that matches a route when it is sent keeps a copy of the
steps (its flow) and only the current step's approvers decide; no match keeps the module's built-in steps.

  match / start(db, kind, item, emp)   the first matching active route (the person's company first, then every
                                       company; lower priority first) copied into a flow; None = built-in steps
  open_flow / check / approve / reject who decides the current step (HR covering the person may step in); the last
                                       approval returns True and the module approves as it always has
  announce(db, flow, user, request)    after the module saved a decision: the audit row; the next step is told
  cancel(db, kind, item_id)            the request was withdrawn or cancelled
  inbox_items / remind                 the Inbox (current approvers only) and the reminders per step
                                       (ApprovalReminder.level = step * 10 + 1 / + 2)
  preview(db, kind, emp, facts)        "Try a Request": the route and the people at each step
"""
from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import and_, exists, or_
from sqlalchemy.orm import Session

from app.core.permissions import area_level, hr_role_of
from app.models.approval_route import ApprovalFlow, ApprovalRoute
from app.models.employee import Employee
from app.models.workflow import ApprovalReminder
from app.services import org_scope, workflow
from app.services.audit_service import log_action
from app.services.notification_service import notify

KINDS = ("leave", "overtime", "correction", "expense")
KIND_LABELS = {"leave": "Leave", "overtime": "Overtime", "correction": "Attendance Correction",
               "expense": "Expense Claim"}
WHAT = {"leave": "leave request", "overtime": "overtime request", "correction": "correction request",
        "expense": "expense claim"}
AREA = {"leave": "leave", "overtime": "attendance", "correction": "attendance", "expense": "expenses"}   # 28 K
RESOURCE = {"leave": "leave_request", "overtime": "overtime", "correction": "attendance_correction",
            "expense": "expense_claim"}
CATEGORY = {"leave": "leave", "overtime": "attendance", "correction": "attendance", "expense": "approval"}
WHO = ("manager", "skip_manager", "department_head", "hr", "finance", "people")
WHO_LABELS = {"manager": "Reporting Manager", "skip_manager": "Skip-level Manager",
              "department_head": "Department Head", "hr": "HR", "finance": "Finance (Pay HR)",
              "people": "Named People"}
HR_STEPS = ("hr", "finance")
OPS = {"eq": "is", "ne": "is not", "in": "is one of", "gt": "is more than", "gte": "is at least",
       "lt": "is less than", "lte": "is at most"}
TYPE_OPS = {"number": ("gt", "gte", "lt", "lte", "eq", "ne"), "choice": ("eq", "ne", "in"), "yes_no": ("eq",)}
MAX_STEPS, MAX_CONDITIONS, MAX_PEOPLE = 5, 10, 20


def _fact(field: str, label: str, kind: str, hint: str = "") -> dict:
    return {"field": field, "label": label, "type": kind, "hint": hint}


_DEPT = _fact("department", "Department", "choice", "The person's department")
FACTS = {
    "leave": (_fact("days", "Days", "number", "Days asked for: a half day is 0.5, short leave 0"),
              _fact("leave_type", "Leave Type", "choice"),
              _fact("paid", "Fully Paid", "yes_no", "No: some days are unpaid (LOP) or the type pays less"), _DEPT),
    "overtime": (_fact("hours", "Hours", "number"), _DEPT),
    "correction": (_fact("days_back", "Days Back", "number", "How many days ago the day to correct was"), _DEPT),
    "expense": (_fact("amount", "Amount", "number", "The claim's total, in the company's currency"),
                _fact("category", "Category", "choice", "Any line of the claim"), _DEPT),
}
BUILTIN = {"leave": "Reporting manager, then HR when the leave needs it (long, unpaid, or a type that always does)",
           "overtime": "Reporting manager (HR Heads when there is none)",
           "correction": "Reporting manager (HR Heads when there is none)",
           "expense": "Reporting manager, then HR / Finance"}


def _err(where, msg: str, status: int = 422) -> HTTPException:
    loc = ["body", *(where if isinstance(where, (list, tuple)) else [where])]
    return HTTPException(status, [{"loc": loc, "msg": msg, "type": "value_error"}])


def _iso(d) -> str | None:
    return d.isoformat() + "Z" if d else None


def _now() -> str:
    return datetime.utcnow().isoformat(timespec="seconds") + "Z"


# ─────────────────────────────────────────────────────────────── people

def _person(db: Session, emp_id) -> Employee | None:
    if not emp_id:
        return None
    return db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == emp_id).first()


def _active(db: Session, ids) -> list[Employee]:
    ids = sorted({int(i) for i in ids or [] if i})
    if not ids:
        return []
    return (db.query(Employee).execution_options(skip_scope=True)
            .filter(Employee.id.in_(ids), Employee.is_active == True).order_by(Employee.id).all())  # noqa: E712


def _names(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids or [] if i}
    if not ids:
        return {}
    return dict(db.query(Employee.id, Employee.name).execution_options(skip_scope=True).filter(Employee.id.in_(ids)))


def may_approve(e: Employee, kind: str) -> bool:
    """A manager, or HR who can work in the kind's area (an auditor only reads)."""
    r = hr_role_of(e)
    if r is None:
        return e.role == "manager"
    if r == "auditor":
        return False
    return r != "custom" or area_level(e, AREA[kind]) == "change"


def _hr(db: Session, kind: str, emp: Employee, finance: bool = False, cache: dict | None = None) -> list[int]:
    """HR covering the person who may decide this kind (Finance: HR with the pay area)."""
    key = ("hr", kind, emp.id, finance)
    if cache is not None and key in cache:
        return cache[key]
    ids = [h.id for h in _active(db, org_scope.hr_covering(db, emp, "pay" if finance else None))
           if h.id != emp.id and may_approve(h, kind)]
    if cache is not None:
        cache[key] = ids
    return ids


def resolve(db: Session, kind: str, step: dict, emp: Employee, day=None,
            cache: dict | None = None) -> tuple[list[int], bool]:
    """Who decides this step for this person now; True when nobody was found (or only the person) and HR
    covering them decides instead."""
    who = step.get("who")
    if who in HR_STEPS:
        ids = _hr(db, kind, emp, who == "finance", cache)
    else:
        found: list[Employee] = []
        if who in ("manager", "skip_manager"):
            boss = _person(db, emp.reporting_manager_id)
            if who == "skip_manager" and boss is not None:
                boss = _person(db, boss.reporting_manager_id)
            if boss is not None and boss.is_active:
                found = [boss, *_active(db, workflow.delegates_of(db, boss.id, day))]
        elif who == "department_head":
            from app.models.department import Department
            head = (db.query(Department.head_id).filter(Department.id == emp.department_id).scalar()
                    if emp.department_id else None)
            found = _active(db, [head])
        elif who == "people":
            found = _active(db, step.get("people"))
        ids = list(dict.fromkeys(e.id for e in found if e.id != emp.id and may_approve(e, kind)))
    return (ids, False) if ids else (_hr(db, kind, emp, cache=cache), True)


def current(db: Session, flow: ApprovalFlow, emp: Employee | None = None, day=None,
            cache: dict | None = None) -> tuple[list[int], bool]:
    """The current step's approvers (empty when the flow has ended)."""
    emp = emp or _person(db, flow.employee_id)
    if emp is None or flow.status != "open" or not flow.steps:
        return [], False
    return resolve(db, flow.kind, flow.steps[flow.step - 1], emp, day, cache)


def approvers_of(db: Session, flow: ApprovalFlow | None, emp: Employee | None = None) -> list[Employee]:
    """The current step's approvers as people (none without a flow)."""
    if flow is None:
        return []
    ids, _ = current(db, flow, emp)
    by = {e.id: e for e in _active(db, ids)}
    return [by[i] for i in ids if i in by]


# ─────────────────────────────────────────────────────────────── matching a route at submit

def facts(db: Session, kind: str, item, emp: Employee) -> dict:
    """What a route's conditions read about a request."""
    out = {"department": emp.department or ""}
    if kind == "leave":
        from app.services import leave_types
        lt = leave_types.get(db, item.leave_type)
        out.update(days=float(item.days_requested or 0), leave_type=item.leave_type,
                   paid="no" if item.is_lop or (lt is not None and lt.pays_less) else "yes")
    elif kind == "overtime":
        out["hours"] = float(item.hours or 0)
    elif kind == "correction":
        from app.services import location_service
        today = location_service.now_in(location_service.timezone_for(db, emp)).date()
        out["days_back"] = max(0, (today - item.date).days)
    elif kind == "expense":
        out.update(amount=round(float(item.total or 0), 2), category=sorted({ln.category for ln in item.lines}))
    return out


def matches(conditions: list, facts_: dict) -> bool:
    """workflow.matches, with list facts (a claim's categories): any one matches; "is not": none does."""
    for c in conditions or []:
        field, v = c.get("field"), facts_.get(c.get("field"))
        if isinstance(v, (list, tuple)):
            hits = [workflow.matches([c], {field: x}) for x in v]
            ok = all(hits) if c.get("op") == "ne" else any(hits)
        else:
            ok = workflow.matches([c], {field: v})
        if not ok:
            return False
    return True


def match(db: Session, kind: str, emp: Employee, facts_: dict) -> ApprovalRoute | None:
    ent = org_scope.entity_of(db, emp)
    rows = (db.query(ApprovalRoute)
            .filter(ApprovalRoute.kind == kind, ApprovalRoute.active == True,  # noqa: E712
                    or_(ApprovalRoute.entity_id.is_(None), ApprovalRoute.entity_id == (ent.id if ent else -1)))
            .all())
    rows.sort(key=lambda r: (r.entity_id is None, r.priority or 0, r.id))
    return next((r for r in rows if r.steps and matches(r.conditions, facts_)), None)


def start(db: Session, kind: str, item, emp: Employee) -> ApprovalFlow | None:
    """When a request is sent: the matching route's steps copied into its flow; None keeps the built-in steps.
    A claim sent again starts over, from the routes as they are then. No commit."""
    if item.id is None:
        db.flush()
    route = match(db, kind, emp, facts(db, kind, item, emp))
    old = db.query(ApprovalFlow).filter(ApprovalFlow.kind == kind, ApprovalFlow.item_id == item.id).first()
    if old is not None:
        db.query(ApprovalReminder).filter(ApprovalReminder.kind == kind, ApprovalReminder.item_id == item.id,
                                          ApprovalReminder.level > 10).delete(synchronize_session=False)
        if route is None:
            db.delete(old)
    if route is None:
        return None
    flow = old or ApprovalFlow(kind=kind, item_id=item.id)
    flow.employee_id, flow.route_id, flow.route_name = emp.id, route.id, route.name
    flow.steps = [{"name": s.get("name"), "who": s.get("who"), "people": list(s.get("people") or [])}
                  for s in route.steps]
    flow.step, flow.history, flow.since, flow.status = 1, [], datetime.utcnow(), "open"
    if old is None:
        db.add(flow)
    db.flush()
    return flow


def waiting_status(flow: ApprovalFlow, waiting: str = "pending", hr_waiting: str = "pending_hr") -> str:
    """A routed request is with HR (pending_hr) only while an HR or Finance step is current."""
    return hr_waiting if flow.steps[flow.step - 1].get("who") in HR_STEPS else waiting


# ─────────────────────────────────────────────────────────────── deciding

def open_flow(db: Session, kind: str, item_id: int, lock: bool = False) -> ApprovalFlow | None:
    q = db.query(ApprovalFlow).filter(ApprovalFlow.kind == kind, ApprovalFlow.item_id == item_id,
                                      ApprovalFlow.status == "open")
    if lock:                                              # one decision at a time
        q = q.with_for_update().populate_existing()
    return q.first()


def flow_of(db: Session, kind: str, item_id: int) -> ApprovalFlow | None:
    return db.query(ApprovalFlow).filter(ApprovalFlow.kind == kind, ApprovalFlow.item_id == item_id).first()


def open_keys(db: Session) -> set[tuple[str, int]]:
    return {(k, i) for k, i in db.query(ApprovalFlow.kind, ApprovalFlow.item_id).filter(ApprovalFlow.status == "open")}


def unrouted(kind: str, id_col):
    """SQL: the request has no open flow (its module's built-in steps apply)."""
    return ~exists().where(and_(ApprovalFlow.kind == kind, ApprovalFlow.item_id == id_col,
                                ApprovalFlow.status == "open"))


def _how(db: Session, flow: ApprovalFlow, user: Employee, emp: Employee | None = None,
         cache: dict | None = None) -> str | None:
    if flow.status != "open" or user.id == flow.employee_id:
        return None
    emp = emp or _person(db, flow.employee_id)
    if emp is None:
        return None
    ids, _ = current(db, flow, emp, cache=cache)
    if user.id in ids:
        return "approver"
    if user.role == "admin" and user.id in _hr(db, flow.kind, emp, cache=cache):
        return "stepped_in"
    return None


def may(db: Session, flow: ApprovalFlow | None, user: Employee) -> str | None:
    """How `user` may decide the current step now (approver / stepped_in), or None. Never their own request."""
    return _how(db, flow, user) if flow is not None else None


def check(db: Session, flow: ApprovalFlow, user: Employee) -> str:
    """Who `user` decides the current step as, or 403; nothing changes. The requester never decides (a company's
    only HR person decides their own request, as today, audited)."""
    if flow.status != "open":
        raise HTTPException(409, f"This request is already {flow.status}")
    what = WHAT[flow.kind]
    if user.id == flow.employee_id:
        if user.role != "admin":
            raise HTTPException(403, f"You cannot decide on your own {what}")
        from app.core.dependencies import ensure_hr_not_deciding_own
        ensure_hr_not_deciding_own(db, user, user.id, what)
        how = "stepped_in"
    else:
        how = _how(db, flow, user)
    if how is None:
        step = flow.steps[flow.step - 1]
        raise HTTPException(403, f"Not your step: this {what} waits for {step.get('name')} "
                                 f"(step {flow.step} of {len(flow.steps)})")
    flow._decider = (user.id, flow.step, how)
    return how


def _as(db: Session, flow: ApprovalFlow, user: Employee) -> str:
    got = getattr(flow, "_decider", None)
    return got[2] if got and got[:2] == (user.id, flow.step) else check(db, flow, user)


def _record(flow: ApprovalFlow, user: Employee, how: str, action: str, note: str | None) -> None:
    step = flow.steps[flow.step - 1]
    flow.history = [*(flow.history or []), {"step": flow.step, "name": step.get("name"), "by": user.id,
                                            "by_name": user.name, "as": how, "action": action,
                                            "note": (note or "").strip()[:500] or None, "at": _now()}]
    flow._decider = None


def approve(db: Session, flow: ApprovalFlow, user: Employee, note: str | None = None) -> bool:
    """The current step approved (checked first). True when it was the last step: the module approves the request
    now. No commit: the module saves it with its own change, then calls announce."""
    how = _as(db, flow, user)
    _record(flow, user, how, "approved", note)
    if flow.step >= len(flow.steps):
        flow.status = "approved"
        return True
    flow.step, flow.since = flow.step + 1, datetime.utcnow()
    return False


def reject(db: Session, flow: ApprovalFlow, user: Employee, note: str | None = None) -> None:
    """A rejection at any step ends the flow (checked first); the module rejects the request. No commit."""
    how = _as(db, flow, user)
    _record(flow, user, how, "rejected", note)
    flow.status = "rejected"


def cancel(db: Session, kind: str, item_id: int, by_id: int | None = None) -> None:
    """The request was withdrawn or cancelled: its open flow ends. No commit."""
    flow = open_flow(db, kind, item_id)
    if flow is not None:
        flow.history = [*(flow.history or []), {"step": flow.step, "by": by_id, "action": "cancelled", "at": _now()}]
        flow.status = "cancelled"


def _item(db: Session, kind: str, item_id: int):
    if kind == "leave":
        from app.models.leave import LeaveRequest as M
    elif kind == "overtime":
        from app.models.org import OvertimeApproval as M
    elif kind == "correction":
        from app.models.timesheet import AttendanceCorrection as M
    else:
        from app.models.expense import ExpenseClaim as M
    return db.query(M).execution_options(skip_scope=True).filter(M.id == item_id).first()


def describe(db: Session, kind: str, item_id: int) -> str:
    """A request in a few words, for notifications: "Casual Leave (12 Jan to 14 Jan)"."""
    from app.services.inbox import _day
    item = _item(db, kind, item_id)
    if item is None:
        return WHAT[kind]
    if kind == "leave":
        from app.services import leave_types
        span = _day(item.start_date) + ("" if item.start_date == item.end_date else f" to {_day(item.end_date)}")
        return f"{leave_types.label(db, item.leave_type)} ({span})"
    if kind == "overtime":
        return f"{item.hours:g} h overtime on {_day(item.date)}"
    if kind == "correction":
        return f"attendance correction for {_day(item.date)}"
    from app.services.expenses import _money
    return f"expense claim \"{item.title}\" ({_money(item.currency, item.total)})"


def _link(kind: str, item_id: int) -> str:
    return {"leave": "/leaves?tab=history", "overtime": "/attendance", "correction": "/attendance"}.get(
        kind, f"/expenses/claims/{item_id}")


def tell(db: Session, flow: ApprovalFlow, by_id: int | None = None, what: str | None = None) -> list[int]:
    """Tell the current step's approvers that the request waits for them."""
    emp = _person(db, flow.employee_id)
    ids, _ = current(db, flow, emp)
    what = what or describe(db, flow.kind, flow.item_id)
    step = flow.steps[flow.step - 1]
    for i in ids:
        notify(db, i, title=f"{KIND_LABELS[flow.kind]} awaiting approval",
               message=f"{emp.name if emp else 'Someone'}'s {what} waits for you: {step.get('name')} "
                       f"(step {flow.step} of {len(flow.steps)}).",
               category=CATEGORY[flow.kind], link="/inbox", created_by=by_id, event="approval_waiting")
    return ids


def announce(db: Session, flow: ApprovalFlow | None, user: Employee, request=None) -> None:
    """After the module saved a decision on a routed request: the audit row; when the request moved on, the next
    step's approvers and the person are told."""
    if flow is None or not flow.history:
        return
    last = flow.history[-1]
    if last.get("by") != user.id or last.get("action") not in ("approved", "rejected"):
        return
    log_action(db, f"approval_step_{last['action']}", user.id,
               {"kind": flow.kind, "item_id": flow.item_id, "route": flow.route_name, "step": last.get("step"),
                "step_name": last.get("name"), "as": last.get("as"), "note": last.get("note")},
               request=request, resource_type=RESOURCE[flow.kind], resource_id=flow.item_id)
    if flow.status != "open":
        return
    what = describe(db, flow.kind, flow.item_id)
    tell(db, flow, user.id, what)
    nxt = flow.steps[flow.step - 1]
    notify(db, flow.employee_id, title=f"{KIND_LABELS[flow.kind]}: step {last.get('step')} approved",
           message=f"{user.name} approved your {what}. It now waits for {nxt.get('name')} "
                   f"(step {flow.step} of {len(flow.steps)}).",
           category=CATEGORY[flow.kind], link=_link(flow.kind, flow.item_id), created_by=user.id)


# ─────────────────────────────────────────────────────────────── who sees a flow

def may_view(db: Session, flow: ApprovalFlow, user: Employee) -> bool:
    """The person, HR (their scope filters the query), their manager, and the route's approvers now or before."""
    if user.id == flow.employee_id or user.role == "admin":
        return True
    from app.core.dependencies import is_manager_of
    if is_manager_of(user, flow.employee_id, db) or any(h.get("by") == user.id for h in flow.history or []):
        return True
    return flow.status == "open" and user.id in current(db, flow)[0]


def sees(db: Session, kind: str, item_id: int, user: Employee) -> bool:
    """A routed request's approvers may open it though the person is not in their team."""
    flow = flow_of(db, kind, item_id)
    return flow is not None and may_view(db, flow, user)


def view(db: Session, flow: ApprovalFlow, viewer: Employee | None = None) -> dict:
    """The steps (approved / rejected / current / waiting), who decides now and whether the viewer may."""
    emp = _person(db, flow.employee_id)
    hist = flow.history or []
    ids, fallback = current(db, flow, emp) if emp is not None else ([], False)
    names = _names(db, [*ids, *[h.get("by") for h in hist]])
    steps = []
    for i, s in enumerate(flow.steps or [], start=1):
        h = next((x for x in reversed(hist) if x.get("step") == i and x.get("action") in ("approved", "rejected")),
                 None)
        state = h["action"] if h else "current" if flow.status == "open" and i == flow.step else "waiting"
        steps.append({"n": i, "name": s.get("name"), "who": s.get("who"), "who_label": WHO_LABELS.get(s.get("who")),
                      "state": state,
                      "by": {"id": h.get("by"), "name": h.get("by_name") or names.get(h.get("by"))} if h else None,
                      "as": h.get("as") if h else None, "at": h.get("at") if h else None,
                      "note": h.get("note") if h else None,
                      "approvers": [{"id": x, "name": names.get(x)} for x in ids] if state == "current" else [],
                      "fallback": bool(fallback) if state == "current" else False})
    cur = flow.steps[flow.step - 1] if flow.steps else {}
    how = _how(db, flow, viewer, emp) if viewer is not None and emp is not None else None
    return {"kind": flow.kind, "item_id": flow.item_id, "route_name": flow.route_name, "status": flow.status,
            "step": flow.step, "steps_count": len(flow.steps or []), "current_name": cur.get("name"),
            "since": _iso(flow.since), "steps": steps, "can_decide": how is not None, "as": how}


def brief(db: Session, kind: str, item_id: int, viewer: Employee) -> dict | None:
    """The flow's view for a request page, when there is one the viewer may see."""
    flow = flow_of(db, kind, item_id)
    return view(db, flow, viewer) if flow is not None and may_view(db, flow, viewer) else None


# ─────────────────────────────────────────────────────────────── Inbox and reminders

def _maybe(step: dict, emp: Employee, user: Employee, bosses: set, heads: set, top: dict) -> bool:
    """A cheap first look (before resolving the step): could this manager decide it?"""
    who = step.get("who")
    if who == "manager":
        return emp.reporting_manager_id in bosses
    if who == "skip_manager":
        return top.get(emp.reporting_manager_id) in bosses
    if who == "department_head":
        return emp.department_id in heads
    return who == "people" and user.id in (step.get("people") or [])


def inbox_items(db: Session, user: Employee) -> list[dict]:
    """Routed requests whose current step this person decides (a manager step: the manager and their stand-ins).
    HR who could step in find them on the module's own page."""
    if user.role not in ("manager", "admin") or hr_role_of(user) == "auditor":
        return []
    flows = (db.query(ApprovalFlow).filter(ApprovalFlow.status == "open", ApprovalFlow.employee_id != user.id)
             .order_by(ApprovalFlow.since, ApprovalFlow.id).limit(1000).all())
    if not flows:
        return []
    hr = user.role == "admin"
    people = {e.id: e for e in db.query(Employee).execution_options(skip_scope=True)
              .filter(Employee.id.in_({f.employee_id for f in flows}))}
    bosses, heads, top = set(), set(), {}
    if not hr:
        from app.models.department import Department
        bosses = {user.id, *workflow.delegators_for(db, user)}
        heads = {i for (i,) in db.query(Department.id).filter(Department.head_id == user.id)}
        mgrs = {p.reporting_manager_id for p in people.values() if p.reporting_manager_id}
        top = dict(db.query(Employee.id, Employee.reporting_manager_id).execution_options(skip_scope=True)
                   .filter(Employee.id.in_(mgrs or [-1])))
    out, cache = [], {}
    for f in flows:
        emp = people.get(f.employee_id)
        if emp is None or not f.steps:
            continue
        if not hr and not _maybe(f.steps[f.step - 1], emp, user, bosses, heads, top):
            continue
        if user.id not in current(db, f, emp, cache=cache)[0]:
            continue
        item = _inbox_item(db, f, emp, user, cache)
        if item is not None:
            out.append(item)
    return out


def _inbox_item(db: Session, f: ApprovalFlow, emp: Employee, user: Employee, cache: dict) -> dict | None:
    from app.services import inbox as ib
    item = _item(db, f.kind, f.item_id)
    if item is None:
        return None
    step = f.steps[f.step - 1]
    at = f"step {f.step} of {len(f.steps)}: {step.get('name')}"
    base = {"id": item.id, "employee": ib._emp(emp), "created_at": ib._iso(f.since), "overdue": ib._overdue(f.since)}
    if f.kind == "leave":
        if item.status not in ("pending", "pending_hr"):
            return None
        from app.services import leave_types
        if "leave_catalog" not in cache:
            cache["leave_catalog"] = leave_types.catalog(db)
        cat = cache["leave_catalog"]
        days = f"{item.days_requested:g} day(s)" if item.days_requested else f"{item.hours or 0:g} h"
        when = (ib._day(item.start_date) if item.start_date == item.end_date
                else f"{ib._day(item.start_date)} – {ib._day(item.end_date)}")
        name = leave_types.label_for(db, item.leave_type, user, item.employee_id, cat=cat)
        return {**base, "kind": "leave", "title": f"Leave: {emp.name}",
                "subtitle": f"{name} · {days} · {when}{ib._leave_pay_note(item, cat.get(item.leave_type))} · {at}",
                "link": "/leaves", "actions": ib._decide("leave", "PUT", f"/api/leaves/{item.id}", True)}
    if f.kind in ("overtime", "correction"):
        if item.status != "pending":
            return None
        if f.kind == "overtime":
            return {**base, "kind": "overtime", "title": f"Overtime: {emp.name}",
                    "subtitle": f"{item.hours:g} h on {ib._day(item.date)}"
                                + (f" · {item.reason}" if item.reason else "") + f" · {at}",
                    "link": "/compliance?tab=overtime",
                    "actions": ib._decide("overtime", "POST", f"/api/overtime/{item.id}", True)}
        return {**base, "kind": "correction", "title": f"Attendance correction: {emp.name}",
                "subtitle": ib._day(item.date) + (f" · {item.reason}" if item.reason else "") + f" · {at}",
                "link": "/timesheets",
                "actions": ib._decide("correction", "POST", f"/api/attendance/corrections/{item.id}", True)}
    if item.status not in ("submitted", "pending_hr"):
        return None
    from app.services.expenses import _money
    path = f"/api/expenses/claims/{item.id}/{'hr' if item.status == 'pending_hr' else 'manager'}"
    return {**base, "kind": "expense", "title": f"Expense claim: {emp.name}",
            "subtitle": f"{item.title} · {_money(item.currency, item.total)} · {at}",
            "link": f"/expenses/claims/{item.id}",
            "actions": [{"action": "approve", "method": "POST", "path": f"{path}/approve", "needs_note": False},
                        {"action": "reject", "method": "POST", "path": f"{path}/reject", "needs_note": True,
                         "note_required": True, "label": "Send back"}]}


def remind(db: Session, now: datetime, sla: dict, done: set, sent: dict) -> None:
    """Routed requests, per step: the step's approvers after the kind's remind hours, then their own managers and
    HR covering the person after the escalate hours (levels step*10+1 / +2, once each a step). No commit."""
    cache: dict = {}
    for f in db.query(ApprovalFlow).filter(ApprovalFlow.status == "open").order_by(ApprovalFlow.id).all():
        emp = _person(db, f.employee_id)
        if emp is None or not f.steps or f.since is None:
            continue
        step = f.steps[f.step - 1]
        hr_key = f"{f.kind}_hr"
        rule = sla.get(hr_key if step.get("who") in HR_STEPS and hr_key in sla else f.kind) or sla.get(f.kind)
        age, lvl = (now - f.since).total_seconds() / 3600, f.step * 10
        if rule is None or age < rule["remind_hours"]:
            continue
        ids, _ = current(db, f, emp, now.date(), cache)
        what = describe(db, f.kind, f.item_id)
        at = f"{step.get('name')} (step {f.step} of {len(f.steps)})"
        if (f.kind, f.item_id, lvl + 1) not in done:
            for a in ids:
                notify(db, a, title="Waiting for your approval", category="approval", link="/inbox", commit=False,
                       message=f"{emp.name}'s {what} has waited {int(age)} h for {at}.")
            db.add(ApprovalReminder(kind=f.kind, item_id=f.item_id, level=lvl + 1, sent_at=now))
            sent["reminders"] += 1
        if age >= rule["escalate_hours"] and (f.kind, f.item_id, lvl + 2) not in done:
            above = {p.reporting_manager_id for p in _active(db, ids) if p.reporting_manager_id}
            targets = {p.id for p in _active(db, above)} | set(_hr(db, f.kind, emp, cache=cache))
            targets.discard(emp.id)
            for t in sorted(targets):
                notify(db, t, title="Overdue approval", category="approval", link="/inbox", commit=False,
                       message=f"{emp.name}'s {what} has waited {int(age)} h for {at}.")
            db.add(ApprovalReminder(kind=f.kind, item_id=f.item_id, level=lvl + 2, sent_at=now))
            sent["escalations"] += 1


# ─────────────────────────────────────────────────────────────── routes: HR's designer

def _clean_conditions(kind: str, raw) -> list[dict]:
    if raw is None:
        raw = []
    if not isinstance(raw, list) or len(raw) > MAX_CONDITIONS:
        raise _err("conditions", f"Up to {MAX_CONDITIONS} conditions")
    known = {f["field"]: f for f in FACTS[kind]}
    out = []
    for i, c in enumerate(raw):
        where = ["conditions", i]
        if not isinstance(c, dict):
            raise _err(where, "A condition is {field, op, value}")
        fact = known.get(c.get("field"))
        if fact is None:
            raise _err(where + ["field"], f"Choose a detail of the {KIND_LABELS[kind].lower()}")
        op = c.get("op") or "eq"
        if op not in TYPE_OPS[fact["type"]]:
            raise _err(where + ["op"], f"{fact['label']}: {', '.join(OPS[o] for o in TYPE_OPS[fact['type']])}")
        v = c.get("value")
        if fact["type"] == "number":
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise _err(where + ["value"], "Enter a number") from None
            if not 0 <= v <= 1e9:
                raise _err(where + ["value"], "A number from 0 up")
            v = int(v) if v.is_integer() else round(v, 2)
        elif op == "in":
            vals = v if isinstance(v, list) else str(v or "").split(",")
            v = list(dict.fromkeys(str(x).strip()[:100] for x in vals if str(x).strip()))[:50]
            if not v:
                raise _err(where + ["value"], "Choose at least one")
        else:
            v = str(v if v is not None else "").strip()[:100]
            if not v:
                raise _err(where + ["value"], "Enter a value")
            if fact["type"] == "yes_no":
                v = v.lower()
                if v not in ("yes", "no"):
                    raise _err(where + ["value"], "Yes or no")
        out.append({"field": fact["field"], "op": op, "value": v})
    return out


def _clean_steps(db: Session, kind: str, raw) -> list[dict]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_STEPS:
        raise _err("steps", f"One to {MAX_STEPS} steps")
    out = []
    for i, s in enumerate(raw):
        where = ["steps", i]
        if not isinstance(s, dict):
            raise _err(where, "A step is {name, who, people}")
        name = " ".join(str(s.get("name") or "").split())
        if not 2 <= len(name) <= 40:
            raise _err(where + ["name"], "The step's name, 2 to 40 characters")
        who = s.get("who")
        if who not in WHO:
            raise _err(where + ["who"], "Choose who approves")
        people: list[int] = []
        if who == "people":
            try:
                people = sorted({int(x) for x in s.get("people") or []})
            except (TypeError, ValueError):
                raise _err(where + ["people"], "People are employee ids") from None
            if not people:
                raise _err(where + ["people"], "Name at least one person")
            if len(people) > MAX_PEOPLE:
                raise _err(where + ["people"], f"Up to {MAX_PEOPLE} people")
            ok = {e.id for e in _active(db, people) if may_approve(e, kind)}
            if set(people) - ok:
                raise _err(where + ["people"], f"Approvers are active managers, or HR who work on "
                                               f"{KIND_LABELS[kind].lower()}")
        out.append({"name": name, "who": who, "people": people})
    return out


def _entity(db: Session, user: Employee, entity_id) -> int | None:
    if entity_id is None:
        if not org_scope.is_group_hr(db, user):
            raise _err("entity_id", "Choose your company: a route for every company is set by Group HR")
        return None
    from app.models.org import LegalEntity
    ent = db.query(LegalEntity).filter(LegalEntity.id == entity_id).first()          # a scoped HR Head: theirs
    if ent is None:
        raise _err("entity_id", "Choose a company")
    return ent.id


def editable(db: Session, user: Employee, r: ApprovalRoute) -> None:
    """An HR Head limited to some companies changes only their companies' routes; Group HR every one."""
    if r.entity_id is None:
        if not org_scope.is_group_hr(db, user):
            raise HTTPException(403, "A route for every company is changed by Group HR")
        return
    ents = org_scope.visible_entity_ids(db)
    if ents is not None and r.entity_id not in ents:
        raise HTTPException(404, "Route not found")


def save_route(db: Session, user: Employee, data: dict, r: ApprovalRoute | None = None) -> ApprovalRoute:
    """Add a route (r None) or change the given fields of one. Flows already started keep their own steps."""
    kind = r.kind if r is not None else data.get("kind")
    if kind not in KINDS:
        raise _err("kind", f"One of {', '.join(KINDS)}")
    new = r is None
    if new:
        r = ApprovalRoute(kind=kind, created_by=user.id)
    else:
        editable(db, user, r)
    if new or "name" in data:
        name = " ".join(str(data.get("name") or "").split())
        if not 2 <= len(name) <= 120:
            raise _err("name", "The route's name, 2 to 120 characters")
        r.name = name
    if new or "entity_id" in data:
        r.entity_id = _entity(db, user, data.get("entity_id"))
    if new or "conditions" in data:
        r.conditions = _clean_conditions(kind, data.get("conditions"))
    if new or "steps" in data:
        r.steps = _clean_steps(db, kind, data.get("steps"))
    if new or "priority" in data:
        try:
            p = int(data.get("priority") if data.get("priority") is not None else 100)
        except (TypeError, ValueError):
            raise _err("priority", "A whole number, 1 to 999") from None
        if not 1 <= p <= 999:
            raise _err("priority", "A whole number, 1 to 999")
        r.priority = p
    if new or "active" in data:
        r.active = bool(data.get("active", True))
    r.updated_by, r.updated_at = user.id, datetime.utcnow()
    if new:
        db.add(r)
    db.commit()
    db.refresh(r)
    return r


def routes(db: Session) -> list[ApprovalRoute]:
    """The routes this HR person sees: every company's, and their own companies' (in the order they are tried)."""
    q = db.query(ApprovalRoute)
    ents = org_scope.visible_entity_ids(db)
    if ents is not None:
        q = q.filter(or_(ApprovalRoute.entity_id.is_(None), ApprovalRoute.entity_id.in_(sorted(ents) or [-1])))
    rows = q.all()
    rows.sort(key=lambda r: (KINDS.index(r.kind) if r.kind in KINDS else 9, r.entity_id is None, r.entity_id or 0,
                             r.priority or 0, r.id))
    return rows


def route_views(db: Session, rows: list[ApprovalRoute]) -> dict:
    from sqlalchemy import func

    from app.models.org import LegalEntity
    ids = [r.id for r in rows]
    counts = dict(db.query(ApprovalFlow.route_id, func.count(ApprovalFlow.id))
                  .filter(ApprovalFlow.route_id.in_(ids or [-1]), ApprovalFlow.status == "open")
                  .group_by(ApprovalFlow.route_id).all())
    ents = dict(db.query(LegalEntity.id, LegalEntity.name).execution_options(skip_scope=True))
    names = _names(db, {p for r in rows for s in (r.steps or []) for p in s.get("people") or []}
                   | {r.updated_by or r.created_by for r in rows})
    return {"routes": [{"id": r.id, "kind": r.kind, "kind_label": KIND_LABELS.get(r.kind, r.kind),
                        "entity_id": r.entity_id, "entity": ents.get(r.entity_id) if r.entity_id else None,
                        "name": r.name, "conditions": r.conditions or [], "steps": r.steps or [],
                        "priority": r.priority, "active": bool(r.active), "open_flows": counts.get(r.id, 0),
                        "updated_at": _iso(r.updated_at or r.created_at),
                        "updated_by": names.get(r.updated_by or r.created_by)} for r in rows],
            "people": {str(k): v for k, v in names.items()}}


def meta(db: Session, user: Employee) -> dict:
    """What the designer offers: the kinds and their facts (with choices), who a step may go to, the companies."""
    from app.models.department import Department
    from app.models.org import LegalEntity
    from app.services import expenses, leave_types
    options = {
        "leave_type": [{"value": c, "label": t.name() + ("" if t.active else " (off)")}
                       for c, t in leave_types.catalog(db).items()],
        "category": [{"value": k, "label": v} for k, v in expenses.LABELS.items()],
        "department": [{"value": d.name, "label": d.name} for d in db.query(Department)
                       .filter(Department.is_active == True).order_by(Department.name)],  # noqa: E712
        "paid": [{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}],
    }
    return {"kinds": [{"key": k, "label": KIND_LABELS[k], "builtin": BUILTIN[k],
                       "facts": [{**f, "ops": list(TYPE_OPS[f["type"]]), "options": options.get(f["field"], [])}
                                 for f in FACTS[k]]} for k in KINDS],
            "who": [{"value": w, "label": WHO_LABELS[w]} for w in WHO],
            "ops": [{"value": k, "label": v} for k, v in OPS.items()],
            "entities": [{"id": e.id, "name": e.name} for e in db.query(LegalEntity)
                         .filter(LegalEntity.is_active == True).order_by(LegalEntity.name)],  # noqa: E712
            "group_hr": org_scope.is_group_hr(db, user), "max_steps": MAX_STEPS, "max_conditions": MAX_CONDITIONS}


def preview(db: Session, kind: str, emp: Employee, given: dict | None) -> dict:
    """"Try a Request": the route this person's request with these facts would take, and who decides each step
    today; or the built-in steps when no route applies. Changes nothing."""
    f: dict = {"department": emp.department or ""}
    for fact in FACTS[kind]:
        v = (given or {}).get(fact["field"])
        if v in (None, "", []):
            continue
        if fact["type"] == "number":
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise _err(["facts", fact["field"]], "Enter a number") from None
        elif fact["field"] == "category":
            v = [str(x) for x in v] if isinstance(v, list) else [str(v)]
        else:
            v = str(v)
        f[fact["field"]] = v
    route = match(db, kind, emp, f)
    out = {"kind": kind, "employee": {"id": emp.id, "name": emp.name}, "facts": f, "route": None,
           "builtin": BUILTIN[kind], "steps": []}
    if route is None:
        return out
    out.update(route={"id": route.id, "name": route.name, "entity_id": route.entity_id}, builtin=None)
    for i, s in enumerate(route.steps, start=1):
        ids, fallback = resolve(db, kind, s, emp)
        names = _names(db, ids)
        out["steps"].append({"n": i, "name": s.get("name"), "who": s.get("who"),
                             "who_label": WHO_LABELS.get(s.get("who")),
                             "people": [{"id": x, "name": names.get(x)} for x in ids], "fallback": fallback})
    return out
