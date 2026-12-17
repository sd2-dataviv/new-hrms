"""
34 B: manpower planning and the headcount budget.

  settings_of / save_settings        the approval levels (company-set) and the extra level for over-plan requisitions
  plan_create / plan_update          a draft per entity and financial year; lines dept x site x designation
  plan_submit / plan_decide          draft -> submitted -> each level approves -> approved and locked
  plan_revise                        a change after approval: a new draft version (the old one is kept)
  export_xlsx / import_xlsx          the lines as an Excel sheet, both ways
  plan_vs_actual                     heads (active, open requisitions, accepted offers, joiners) and payroll cost
  check_requisition                  the plan check of a new-position requisition ("Over plan by N")
  inbox_items / pending_for_sla      for the Inbox and the approval reminders (services/workflow.py)
"""
from __future__ import annotations

import io
import json
import math
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.permissions import hr_area_allowed, hr_role_of
from app.models.app_setting import AppSetting
from app.models.department import Department
from app.models.employee import Employee
from app.models.location import Location
from app.models.manpower import GRANULARITY, HeadcountPlan, HeadcountPlanLine
from app.models.org import HRScope, LegalEntity
from app.services import org_scope
from app.services.audit_service import log_action

SETTINGS_KEY = "manpower"
WHO = ("hr", "group_hr", "finance", "department_head", "people")
WHO_LABELS = {"hr": "HR (of the company)", "group_hr": "Group HR", "finance": "Finance (pay HR)",
              "department_head": "Department head", "people": "Named people"}
DEFAULTS = {"levels": [{"name": "HR", "who": "hr", "people": []}],
            "over_plan": {"name": "Group HR", "who": "group_hr", "people": []}}
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
OFFER_OPEN = ("accepted", "preboarding", "ready")
MAX_HEADS = 100_000


def err(field, msg: str, status: int = 422) -> HTTPException:
    loc = ["body"] + (list(field) if isinstance(field, (list, tuple)) else [field])
    return HTTPException(status, [{"loc": loc, "msg": msg, "type": "value_error"}])


def _iso(d) -> str | None:
    if d is None:
        return None
    return d.isoformat() + ("Z" if isinstance(d, datetime) else "")


def _names(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {i: n for i, n in db.query(Employee.id, Employee.name).execution_options(skip_scope=True)
            .filter(Employee.id.in_(ids))}


# ─────────────────────────────────────────────── settings (approval levels)

def settings_of(db: Session) -> dict:
    row = db.get(AppSetting, SETTINGS_KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    return {"levels": saved.get("levels") or DEFAULTS["levels"], "over_plan": saved.get("over_plan") or DEFAULTS["over_plan"],
            "every_requisition": bool(saved.get("every_requisition"))}


def _level(db: Session, raw, where: list) -> dict:
    if not isinstance(raw, dict):
        raise err(where, "A level is {name, who, people}")
    name = str(raw.get("name") or "").strip()
    if not 2 <= len(name) <= 40:
        raise err(where + ["name"], "The level's name, 2 to 40 characters")
    who = raw.get("who") or "hr"
    if who not in WHO:
        raise err(where + ["who"], f"Who approves: {', '.join(WHO)}")
    people = []
    for x in raw.get("people") or []:
        try:
            people.append(int(x))
        except (TypeError, ValueError):
            raise err(where + ["people"], "People are employee ids") from None
    people = sorted(set(people))
    if people:
        ok = {i for (i,) in db.query(Employee.id).execution_options(skip_scope=True).filter(
            Employee.id.in_(people), Employee.is_active == True, Employee.role.in_(("admin", "manager")))}  # noqa: E712
        if set(people) - ok:
            raise err(where + ["people"], "Approvers are active HR people or managers")
    if who == "people" and not people:
        raise err(where + ["people"], "Name at least one person")
    return {"name": name, "who": who, "people": people}


def save_settings(db: Session, data: dict) -> dict:
    cur = settings_of(db)
    if "levels" in data:
        raw = data["levels"]
        if not isinstance(raw, list) or not 1 <= len(raw) <= 5:
            raise err("levels", "One to five approval levels")
        cur["levels"] = [_level(db, x, ["levels", i]) for i, x in enumerate(raw)]
    if "over_plan" in data:
        cur["over_plan"] = _level(db, data["over_plan"], ["over_plan"])
    if data.get("every_requisition") is not None:          # 48 B1: the business-head stage for every requisition
        cur["every_requisition"] = bool(data["every_requisition"])
    row = db.get(AppSetting, SETTINGS_KEY)
    if row is None:
        db.add(AppSetting(key=SETTINGS_KEY, value=json.dumps(cur)))
    else:
        row.value = json.dumps(cur)
    db.commit()
    return cur


def eligible_ids(db: Session, level: dict, entity_id: int, dept_ids=()) -> set[int]:
    """Who may approve this level for this company: active, never an auditor."""
    who = level.get("who") or "hr"
    ids: set[int] = set()
    if level.get("people"):
        ids |= {i for (i,) in db.query(Employee.id).execution_options(skip_scope=True).filter(
            Employee.id.in_(level["people"]), Employee.is_active == True)}  # noqa: E712
    if who == "department_head":
        heads = {h for (h,) in db.query(Department.head_id).filter(Department.id.in_([d for d in dept_ids if d] or [-1]),
                                                                   Department.head_id.isnot(None))}
        heads = {i for (i,) in db.query(Employee.id).execution_options(skip_scope=True).filter(
            Employee.id.in_(heads or [-1]), Employee.is_active == True)}  # noqa: E712
        if heads:
            return ids | heads
        who = "hr"                                    # no head named: HR decides
    if who in ("hr", "group_hr", "finance"):
        scopes: dict[int, set] = {}
        for emp_id, ent_id in db.query(HRScope.employee_id, HRScope.entity_id).execution_options(skip_scope=True):
            scopes.setdefault(emp_id, set()).add(ent_id)
        for a in db.query(Employee).execution_options(skip_scope=True).filter(
                Employee.role == "admin", Employee.is_active == True):  # noqa: E712
            if hr_role_of(a) == "auditor":
                continue
            if who == "finance" and not hr_area_allowed(a, "pay"):
                continue
            mine = scopes.get(a.id)
            if who == "group_hr" and mine:
                continue
            if mine and entity_id not in mine:
                continue
            ids.add(a.id)
    return ids


def _decider_ok(user: Employee, eligible: set[int], raised_by: int | None, earlier: set[int], what: str) -> None:
    """The person may decide this step: eligible; not their own (nor a second step of theirs) while someone
    else could."""
    if user.id not in eligible:
        raise HTTPException(403, f"You are not an approver for {what}")
    others = eligible - {user.id}
    if user.id == raised_by and others:
        raise HTTPException(403, f"Another person approves your own {what}")
    if user.id in earlier and others - {raised_by}:
        raise HTTPException(403, "Someone else approves this step: you approved an earlier one")


# ─────────────────────────────────────────────── the financial year

def start_month_of(entity: LegalEntity | None) -> int:
    return 4 if entity is None or (entity.country or "").upper() == "IN" else 1


def fy_months(plan) -> list[tuple[int, int]]:
    sm = plan.start_month or 1
    return [(plan.fy_start + (sm - 1 + i) // 12, (sm - 1 + i) % 12 + 1) for i in range(12)]


def fy_label(plan) -> str:
    return str(plan.fy_start) if (plan.start_month or 1) == 1 else f"{plan.fy_start}-{str(plan.fy_start + 1)[-2:]}"


def month_index(plan, day: date) -> int | None:
    i = (day.year * 12 + day.month) - (plan.fy_start * 12 + (plan.start_month or 1))
    return i if 0 <= i < 12 else None


def period_labels(plan) -> list[str]:
    if plan.granularity == "quarter":
        return [f"Q{i + 1}" for i in range(4)]
    return [f"{MONTHS[m - 1]} {y}" for y, m in fy_months(plan)]


def monthly(line: HeadcountPlanLine, granularity: str) -> list[int]:
    hc = [int(x or 0) for x in (line.headcount or [])]
    if granularity == "quarter":
        hc = (hc + [0] * 4)[:4]
        return [hc[i // 3] for i in range(12)]
    return (hc + [0] * 12)[:12]


# ─────────────────────────────────────────────── plans

def _plan_q(db: Session):
    q = db.query(HeadcountPlan)
    ents = org_scope.visible_entity_ids(db)
    if ents is not None:
        q = q.filter(HeadcountPlan.entity_id.in_(ents or [-1]))
    return q


def get_plan(db: Session, plan_id: int) -> HeadcountPlan:
    p = _plan_q(db).filter(HeadcountPlan.id == plan_id).first()
    if p is None:
        raise HTTPException(404, "Plan not found")
    return p


def list_plans(db: Session, entity_id: int | None = None, fy_start: int | None = None) -> list[HeadcountPlan]:
    q = _plan_q(db)
    if entity_id:
        q = q.filter(HeadcountPlan.entity_id == entity_id)
    if fy_start:
        q = q.filter(HeadcountPlan.fy_start == fy_start)
    return q.order_by(HeadcountPlan.fy_start.desc(), HeadcountPlan.entity_id, HeadcountPlan.version.desc()).all()


def plan_view(db: Session, p: HeadcountPlan, lines: bool = True, user: Employee | None = None) -> dict:
    ent = db.query(LegalEntity).execution_options(skip_scope=True).filter(LegalEntity.id == p.entity_id).first()
    names = _names(db, [p.submitted_by, p.approved_by, p.created_by])
    appr = p.approval or {}
    levels = appr.get("levels") or []
    step = appr.get("step") or 0
    out = {"id": p.id, "entity_id": p.entity_id, "entity": ent.name if ent else None, "fy_start": p.fy_start,
           "fy_label": fy_label(p), "start_month": p.start_month, "granularity": p.granularity, "name": p.name,
           "status": p.status, "version": p.version, "parent_id": p.parent_id, "currency": p.currency, "note": p.note,
           "locked": p.locked_at is not None, "locked_at": _iso(p.locked_at),
           "levels": levels, "step": step, "history": appr.get("history") or [],
           "waiting_for": levels[step]["name"] if p.status == "submitted" and step < len(levels) else None,
           "submitted_by": p.submitted_by, "submitted_by_name": names.get(p.submitted_by),
           "submitted_at": _iso(p.submitted_at), "approved_by": p.approved_by,
           "approved_by_name": names.get(p.approved_by), "approved_at": _iso(p.approved_at),
           "decision_note": p.decision_note, "created_by_name": names.get(p.created_by),
           "created_at": _iso(p.created_at), "updated_at": _iso(p.updated_at), "periods": period_labels(p)}
    if lines:
        depts = dict(db.query(Department.id, Department.name))
        locs = dict(db.query(Location.id, Location.name).execution_options(skip_scope=True))
        out["lines"] = [{"id": ln.id, "department_id": ln.department_id, "department": depts.get(ln.department_id),
                         "location_id": ln.location_id, "location": locs.get(ln.location_id),
                         "designation": ln.designation, "headcount": list(ln.headcount or []),
                         "ctc_monthly": ln.ctc_monthly, "note": ln.note,
                         "annual_budget": round(sum(monthly(ln, p.granularity)) * (ln.ctc_monthly or 0), 2)}
                        for ln in p.lines]
        out["annual_budget"] = round(sum(x["annual_budget"] for x in out["lines"]), 2)
    if user is not None:
        out["can_decide"] = can_decide(db, user, p)
    return out


def _entity_locations(db: Session, entity_id: int) -> set[int]:
    _, loc_ids = org_scope._in_entities(db, {entity_id})
    return set(loc_ids)


def _clean_lines(db: Session, p: HeadcountPlan, raw) -> list[dict]:
    if not isinstance(raw, list) or len(raw) > 2000:
        raise err("lines", "Up to 2000 lines, as a list")
    n = 4 if p.granularity == "quarter" else 12
    depts = {d for (d,) in db.query(Department.id)}
    locs = _entity_locations(db, p.entity_id)
    out, seen = [], set()
    for i, ln in enumerate(raw):
        where = ["lines", i]
        if not isinstance(ln, dict):
            raise err(where, "A line is {department_id, location_id, designation, headcount, ctc_monthly}")
        dep, loc = ln.get("department_id") or None, ln.get("location_id") or None
        if dep is not None and int(dep) not in depts:
            raise err(where + ["department_id"], "No such department")
        if loc is not None and int(loc) not in locs:
            raise err(where + ["location_id"], "This site is not one of the company's")
        desig = str(ln.get("designation") or "").strip()[:100] or None
        if not (dep or loc or desig):
            raise err(where, "A line needs a department, a site or a designation")
        hc = ln.get("headcount")
        if not isinstance(hc, list) or len(hc) != n:
            raise err(where + ["headcount"], f"{n} numbers, one a {'quarter' if n == 4 else 'month'}")
        try:
            hc = [int(x or 0) for x in hc]
        except (TypeError, ValueError):
            raise err(where + ["headcount"], "Whole numbers of people") from None
        if any(x < 0 or x > MAX_HEADS for x in hc):
            raise err(where + ["headcount"], f"People: 0 to {MAX_HEADS}")
        try:
            ctc = float(ln.get("ctc_monthly") or 0)
        except (TypeError, ValueError):
            raise err(where + ["ctc_monthly"], "The monthly cost per head is a number") from None
        if not 0 <= ctc <= 100_000_000:
            raise err(where + ["ctc_monthly"], "The monthly cost per head: 0 to 100,000,000")
        key = (dep and int(dep), loc and int(loc), (desig or "").lower())
        if key in seen:
            raise err(where, "The same department, site and designation is on two lines")
        seen.add(key)
        out.append({"department_id": dep and int(dep), "location_id": loc and int(loc), "designation": desig,
                    "headcount": hc, "ctc_monthly": round(ctc, 2),
                    "note": str(ln.get("note") or "").strip()[:200] or None})
    return out


def _set_lines(p: HeadcountPlan, lines: list[dict]) -> None:
    p.lines.clear()
    p.updated_at = datetime.utcnow()             # lines alone don't touch the plan row; the page reloads on this
    for ln in lines:
        p.lines.append(HeadcountPlanLine(**ln))


def plan_create(db: Session, user: Employee, data: dict) -> HeadcountPlan:
    entity_id = org_scope.ensure_entity(db, data.get("entity_id"))
    ent = db.query(LegalEntity).execution_options(skip_scope=True).filter(LegalEntity.id == entity_id).first() \
        if entity_id else None
    if ent is None:
        raise err("entity_id", "Choose the company")
    fy = data.get("fy_start")
    if not isinstance(fy, int) or not 2000 <= fy <= 2100:
        raise err("fy_start", "The year the financial year starts in")
    if db.query(HeadcountPlan.id).filter(HeadcountPlan.entity_id == ent.id, HeadcountPlan.fy_start == fy).first():
        raise HTTPException(409, "This company already has a plan for this year: change it (a new version)")
    gran = data.get("granularity") or "month"
    if gran not in GRANULARITY:
        raise err("granularity", "By month or by quarter")
    p = HeadcountPlan(entity_id=ent.id, fy_start=fy, start_month=data.get("start_month") or start_month_of(ent),
                      granularity=gran, name=(data.get("name") or "").strip()[:120] or None, status="draft", version=1,
                      currency=ent.currency, note=(data.get("note") or "").strip() or None, created_by=user.id)
    if not 1 <= p.start_month <= 12:
        raise err("start_month", "The month the year starts: 1 to 12")
    db.add(p)
    if data.get("lines"):
        _set_lines(p, _clean_lines(db, p, data["lines"]))
    db.flush()
    log_action(db, "headcount_plan_created", user.id, {"entity_id": ent.id, "fy_start": fy},
               resource_type="headcount_plan", resource_id=p.id)
    db.commit()
    return p


def plan_update(db: Session, user: Employee, p: HeadcountPlan, data: dict) -> HeadcountPlan:
    if p.status != "draft":
        raise HTTPException(409, "Only a draft changes: an approved plan is locked (make a new version)")
    if "granularity" in data and data["granularity"] != p.granularity:
        if data["granularity"] not in GRANULARITY:
            raise err("granularity", "By month or by quarter")
        if "lines" not in data and p.lines:
            raise err("granularity", "Send the lines again in the new periods")
        p.granularity = data["granularity"]
    for k in ("name", "note"):
        if k in data:
            setattr(p, k, (data[k] or "").strip() or None)
    if "lines" in data:
        _set_lines(p, _clean_lines(db, p, data["lines"] or []))
    db.flush()
    log_action(db, "headcount_plan_saved", user.id, {"lines": len(p.lines)}, resource_type="headcount_plan",
               resource_id=p.id)
    db.commit()
    return p


def plan_delete(db: Session, user: Employee, p: HeadcountPlan) -> None:
    if p.status != "draft":
        raise HTTPException(409, "Only a draft can be deleted")
    log_action(db, "headcount_plan_deleted", user.id, {"version": p.version}, resource_type="headcount_plan",
               resource_id=p.id)
    db.delete(p)
    db.commit()


def _dept_ids(p: HeadcountPlan) -> list[int]:
    return sorted({ln.department_id for ln in p.lines if ln.department_id})


def _notify(db: Session, ids, title: str, message: str, link: str, by: int | None) -> None:
    from app.services.notification_service import notify
    for i in ids:
        notify(db, i, title, message, category="approval", link=link, created_by=by, commit=False)


def _what(db: Session, p: HeadcountPlan) -> str:
    ent = db.query(LegalEntity.name).execution_options(skip_scope=True).filter(LegalEntity.id == p.entity_id).first()
    return f"{ent[0] if ent else 'Company'} FY {fy_label(p)} v{p.version}"


def plan_submit(db: Session, user: Employee, p: HeadcountPlan) -> HeadcountPlan:
    if p.status != "draft":
        raise HTTPException(409, "Only a draft can be sent for approval")
    if not p.lines:
        raise err("lines", "Add at least one line first")
    levels = settings_of(db)["levels"]
    p.status, p.submitted_by, p.submitted_at, p.decision_note = "submitted", user.id, datetime.utcnow(), None
    hist = list((p.approval or {}).get("history") or [])
    p.approval = {"levels": levels, "step": 0, "history": hist, "since": _iso(p.submitted_at)}
    _notify(db, eligible_ids(db, levels[0], p.entity_id, _dept_ids(p)) - {user.id}, "Headcount plan to approve",
            f"{_what(db, p)}: {levels[0]['name']}", f"/manpower?plan={p.id}", user.id)
    log_action(db, "headcount_plan_submitted", user.id, {"version": p.version}, resource_type="headcount_plan",
               resource_id=p.id)
    db.commit()
    return p


def _round(p: HeadcountPlan) -> str:
    return p.submitted_at.isoformat() if p.submitted_at else ""


def _earlier(p: HeadcountPlan, hist) -> set[int]:
    """Who approved a level in this round (this submission)."""
    return {h["by"] for h in hist or [] if h.get("action") == "approve" and h.get("round") == _round(p)}


def can_decide(db: Session, user: Employee, p: HeadcountPlan) -> bool:
    if p.status != "submitted":
        return False
    appr = p.approval or {}
    levels, step = appr.get("levels") or [], appr.get("step") or 0
    if step >= len(levels):
        return False
    try:
        _decider_ok(user, eligible_ids(db, levels[step], p.entity_id, _dept_ids(p)), p.submitted_by,
                    _earlier(p, appr.get("history")), "this plan")
    except HTTPException:
        return False
    return True


def plan_decide(db: Session, user: Employee, p: HeadcountPlan, approve: bool, note: str | None = None) -> HeadcountPlan:
    if p.status != "submitted":
        raise HTTPException(409, "This plan is not waiting for approval")
    appr = dict(p.approval or {})
    levels, step = appr.get("levels") or [], appr.get("step") or 0
    if step >= len(levels):
        raise HTTPException(409, "This plan has no approval step left")
    lv = levels[step]
    rnd = _round(p)
    hist = list(appr.get("history") or [])
    _decider_ok(user, eligible_ids(db, lv, p.entity_id, _dept_ids(p)), p.submitted_by, _earlier(p, hist), "this plan")
    note = (note or "").strip()[:500] or None
    if not approve and not note:
        raise err("note", "Say why it is not approved")
    now = datetime.utcnow()
    hist.append({"round": rnd, "level": step, "name": lv["name"], "by": user.id, "by_name": user.name,
                 "action": "approve" if approve else "reject", "note": note, "at": _iso(now)})
    link, what = f"/manpower?plan={p.id}", _what(db, p)
    if not approve:
        p.status, p.decision_note = "draft", note
        p.approval = {**appr, "history": hist, "step": step}
        if p.submitted_by and p.submitted_by != user.id:
            _notify(db, [p.submitted_by], "Headcount plan not approved", f"{what}: {note}", link, user.id)
    elif step + 1 < len(levels):
        p.approval = {**appr, "history": hist, "step": step + 1, "since": _iso(now)}
        nxt = levels[step + 1]
        _notify(db, eligible_ids(db, nxt, p.entity_id, _dept_ids(p)) - {user.id, p.submitted_by},
                "Headcount plan to approve", f"{what}: {nxt['name']}", link, user.id)
    else:
        p.approval = {**appr, "history": hist, "step": step + 1}
        p.status, p.approved_by, p.approved_at, p.locked_at = "approved", user.id, now, now
        p.decision_note = note
        for old in db.query(HeadcountPlan).filter(HeadcountPlan.entity_id == p.entity_id,
                                                  HeadcountPlan.fy_start == p.fy_start,
                                                  HeadcountPlan.status == "approved", HeadcountPlan.id != p.id):
            old.status = "superseded"
        if p.submitted_by and p.submitted_by != user.id:
            _notify(db, [p.submitted_by], "Headcount plan approved", f"{what} is approved and locked", link, user.id)
    log_action(db, "headcount_plan_" + ("approved" if approve else "rejected"), user.id,
               {"version": p.version, "level": lv["name"], "note": note}, resource_type="headcount_plan",
               resource_id=p.id)
    db.commit()
    return p


def plan_recall(db: Session, user: Employee, p: HeadcountPlan) -> HeadcountPlan:
    if p.status != "submitted":
        raise HTTPException(409, "Only a plan waiting for approval can be taken back")
    p.status = "draft"
    log_action(db, "headcount_plan_recalled", user.id, {"version": p.version}, resource_type="headcount_plan",
               resource_id=p.id)
    db.commit()
    return p


def plan_revise(db: Session, user: Employee, p: HeadcountPlan) -> HeadcountPlan:
    """A change after approval: a new draft version with the same lines; the approved one stays in force."""
    if p.status != "approved":
        raise HTTPException(409, "Only the approved plan can be changed by a new version")
    open_one = db.query(HeadcountPlan).filter(HeadcountPlan.entity_id == p.entity_id, HeadcountPlan.fy_start == p.fy_start,
                                              HeadcountPlan.status.in_(("draft", "submitted"))).first()
    if open_one is not None:
        raise HTTPException(409, f"Version {open_one.version} is already being changed")
    top = max(v for (v,) in db.query(HeadcountPlan.version).filter(HeadcountPlan.entity_id == p.entity_id,
                                                                    HeadcountPlan.fy_start == p.fy_start))
    n = HeadcountPlan(entity_id=p.entity_id, fy_start=p.fy_start, start_month=p.start_month, granularity=p.granularity,
                      name=p.name, status="draft", version=top + 1, parent_id=p.id, currency=p.currency, note=p.note,
                      created_by=user.id)
    db.add(n)
    for ln in p.lines:
        n.lines.append(HeadcountPlanLine(department_id=ln.department_id, location_id=ln.location_id,
                                         designation=ln.designation, headcount=list(ln.headcount or []),
                                         ctc_monthly=ln.ctc_monthly, note=ln.note))
    db.flush()
    log_action(db, "headcount_plan_revised", user.id, {"from": p.version, "to": n.version},
               resource_type="headcount_plan", resource_id=n.id)
    db.commit()
    return n


def current_plan(db: Session, entity_id: int | None, day: date | None = None) -> HeadcountPlan | None:
    """The approved plan of this company whose financial year holds the day (None: no plan)."""
    if not entity_id:
        return None
    day = day or date.today()
    rows = (db.query(HeadcountPlan).execution_options(skip_scope=True)
            .filter(HeadcountPlan.entity_id == entity_id, HeadcountPlan.status == "approved",
                    HeadcountPlan.fy_start.in_((day.year - 1, day.year)))
            .order_by(HeadcountPlan.version.desc()).all())
    return next((p for p in rows if month_index(p, day) is not None), None)


# ─────────────────────────────────────────────── Excel

def export_xlsx(db: Session, p: HeadcountPlan) -> bytes:
    from app.services.excel import Book
    v = plan_view(db, p)
    heads = ["Department", "Site", "Designation", *v["periods"], "CTC a month per head", "Note"]
    rows = [[ln["department"] or "", ln["location"] or "", ln["designation"] or "", *ln["headcount"],
             ln["ctc_monthly"], ln["note"] or ""] for ln in v["lines"]]
    book = Book()
    book.sheet("Plan", heads, rows, note=f"Headcount plan {v['entity']} FY {v['fy_label']} v{v['version']} "
                                         f"({p.currency or ''}). Empty department / site / designation = any.")
    depts = [d.name for d in db.query(Department).filter(Department.is_active == True).order_by(Department.name)]  # noqa: E712
    locs = [n for (n,) in db.query(Location.name).execution_options(skip_scope=True)
            .filter(Location.id.in_(_entity_locations(db, p.entity_id) or [-1])).order_by(Location.name)]
    book.sheet("Lists", ["Departments", "Sites"],
               [[depts[i] if i < len(depts) else "", locs[i] if i < len(locs) else ""]
                for i in range(max(len(depts), len(locs)))])
    return book.bytes()


def _number(c) -> float | None:
    """A cell as a finite number (an empty cell is 0); text like "25,000" counts; None: not a number."""
    if c is None or c == "":
        return 0.0
    if isinstance(c, bool):
        return None
    if isinstance(c, (int, float)):
        x = float(c)
    else:
        try:
            x = float(str(c).replace(",", "").strip())
        except ValueError:
            return None
    return x if math.isfinite(x) else None


IMPORT_ROWS = 2010           # the lines (2,000 at most) and a few above the header
BLANK_RUN = 200              # rows formatted far down but empty: stop reading after this many in a row


def _sheet_rows(ws) -> list[list]:
    rows, blank, filled = [], 0, 0
    for r in ws.iter_rows(values_only=True):
        r = list(r)
        if any(c not in (None, "") for c in r):
            blank, filled = 0, filled + 1
            if filled > IMPORT_ROWS:
                raise err("file", "Up to 2,000 lines in one sheet")
        else:
            blank += 1
            if blank >= BLANK_RUN:
                break
        rows.append(r)
    return rows


def import_xlsx(db: Session, user: Employee, p: HeadcountPlan, data: bytes) -> dict:
    if p.status != "draft":
        raise HTTPException(409, "Only a draft changes: an approved plan is locked (make a new version)")
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:  # noqa: BLE001
        raise err("file", "Not an Excel file (.xlsx)") from None
    ws = wb["Plan"] if "Plan" in wb.sheetnames else (wb.worksheets[0] if wb.worksheets else None)
    if ws is None or not hasattr(ws, "iter_rows"):
        raise err("file", "The sheet needs the header row: Department, Site, Designation, the periods, CTC")
    try:
        rows = _sheet_rows(ws)
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001  a damaged sheet inside a good zip
        raise err("file", "This Excel file can't be read. Save it again in Excel (.xlsx) and retry.") from None
    hdr = next((i for i, r in enumerate(rows[:10]) if r and str(r[0] or "").strip().lower() == "department"), None)
    if hdr is None:
        raise err("file", "The sheet needs the header row: Department, Site, Designation, the periods, CTC")
    n = 4 if p.granularity == "quarter" else 12
    depts = {d.name.strip().lower(): d.id for d in db.query(Department)}
    locs = {name.strip().lower(): i for i, name in db.query(Location.id, Location.name).execution_options(skip_scope=True)
            .filter(Location.id.in_(_entity_locations(db, p.entity_id) or [-1]))}
    names = [str(x or "").strip() for x in (list(rows[hdr]) + [None] * (n + 5))[:n + 5]]
    show = lambda v: str(v)[:30]  # noqa: E731
    lines, problems, row_of = [], [], []
    for r_no, r in enumerate(rows[hdr + 1:], start=hdr + 2):
        cells = (list(r) + [None] * (n + 5))[:n + 5]
        if not any(c not in (None, "") for c in cells):
            continue
        dname, lname, desig = (str(c or "").strip() for c in cells[:3])
        dep = depts.get(dname.lower()) if dname else None
        loc = locs.get(lname.lower()) if lname else None
        if dname and dep is None:
            problems.append(f"Row {r_no}: no department \"{dname}\"")
        if lname and loc is None:
            problems.append(f"Row {r_no}: \"{lname}\" is not a site of this company")
        nums = [_number(c) for c in cells[3:3 + n + 1]]           # the periods, then the CTC
        bad = next((j for j, x in enumerate(nums) if x is None), None)
        if bad is not None:
            problems.append(f'Row {r_no}, {names[3 + bad] or "column " + str(4 + bad)}: '
                            f'"{show(cells[3 + bad])}" is not a number')
            continue
        frac = next((j for j, x in enumerate(nums[:n]) if x != int(x)), None)
        if frac is not None:
            problems.append(f"Row {r_no}, {names[3 + frac] or 'column ' + str(4 + frac)}: people are whole numbers, "
                            f"not {show(cells[3 + frac])}")
            continue
        hc, ctc = [int(x) for x in nums[:n]], nums[n]
        lines.append({"department_id": dep, "location_id": loc, "designation": desig or None, "headcount": hc,
                      "ctc_monthly": ctc, "note": str(cells[4 + n] or "").strip() or None})
        row_of.append(r_no)
    if problems:
        raise HTTPException(422, [{"loc": ["body", "file"], "msg": m, "type": "value_error"} for m in problems[:50]])
    try:
        clean = _clean_lines(db, p, lines)
    except HTTPException as e:                    # "lines.3.headcount" means nothing in a sheet: say the row
        if e.status_code != 422 or not isinstance(e.detail, list):
            raise
        out = []
        for d in e.detail:
            loc = list(d.get("loc") or [])
            i = loc[2] if len(loc) > 2 and loc[1] == "lines" and isinstance(loc[2], int) else None
            msg = f"Row {row_of[i]}: {d.get('msg')}" if i is not None and i < len(row_of) else d.get("msg")
            out.append({**d, "loc": ["body", "file"], "msg": msg})
        raise HTTPException(422, out) from None
    _set_lines(p, clean)
    db.flush()
    log_action(db, "headcount_plan_imported", user.id, {"lines": len(lines)}, resource_type="headcount_plan",
               resource_id=p.id)
    db.commit()
    return {"lines": len(lines)}


# ─────────────────────────────────────────────── matching people to lines

def best_line(lines, dept_id, loc_id, designation):
    """The most specific line this (department, site, designation) falls in; None: not in the plan."""
    desig = (designation or "").strip().lower()
    best, score = None, -1
    for ln in lines:
        if ln.department_id is not None and ln.department_id != dept_id:
            continue
        if ln.location_id is not None and ln.location_id != loc_id:
            continue
        if ln.designation and ln.designation.strip().lower() != desig:
            continue
        s = (ln.department_id is not None) + (ln.location_id is not None) + bool(ln.designation)
        if s > score:
            best, score = ln, s
    return best


def _taken(db: Session, req_ids) -> dict[int, int]:
    """Per requisition: people already accepted / joined through its vacancy."""
    from app.models.candidate import Candidate
    from app.models.recruit import Application, Vacancy
    if not req_ids:
        return {}
    out: dict[int, int] = {}
    rows = (db.query(Vacancy.requisition_id, Application.candidate_id)
            .join(Application, Application.vacancy_id == Vacancy.id)
            .join(Candidate, Candidate.id == Application.candidate_id)
            .filter(Vacancy.requisition_id.in_(req_ids), Candidate.status.in_(OFFER_OPEN + ("hired",)))
            .distinct().all())
    for rid, _ in rows:
        out[rid] = out.get(rid, 0) + 1
    return out


def _open_requisitions(db: Session, entity_id: int, exclude_id: int | None = None):
    """(requisition, heads still open): new-position / seasonal ones waiting or approved."""
    from app.models.recruit import Requisition
    q = db.query(Requisition).filter(Requisition.entity_id == entity_id, Requisition.status.in_(("pending", "approved")),
                                     Requisition.reason != "replacement")
    if exclude_id:
        q = q.filter(Requisition.id != exclude_id)
    reqs = q.all()
    taken = _taken(db, [r.id for r in reqs])
    return [(r, max(0, (r.headcount or 0) - taken.get(r.id, 0))) for r in reqs]


def _offers(db: Session, loc_ids: set[int]):
    from app.models.candidate import Candidate
    depts = {d.name.strip().lower(): d.id for d in db.query(Department)}
    return [(c, depts.get((c.department or "").strip().lower()))
            for c in db.query(Candidate).execution_options(skip_scope=True)
            .filter(Candidate.status.in_(OFFER_OPEN), Candidate.location_id.in_(loc_ids or [-1]))]


def _people(db: Session, entity_id: int):
    cond, _ = org_scope._in_entities(db, {entity_id})
    return db.query(Employee).filter(cond)


# ─────────────────────────────────────────────── requisitions (§29) against the plan

def check_requisition(db: Session, r) -> dict | None:
    """The plan check of a requisition. None: a replacement, or no approved plan for its year and company
    (then nothing changes)."""
    if r.reason == "replacement":
        return None
    day = r.needed_by or date.today()
    p = current_plan(db, r.entity_id, day)
    if p is None:
        return None
    k = month_index(p, day)
    lines = list(p.lines)
    line = best_line(lines, r.department_id, r.location_id, r.designation)
    planned = monthly(line, p.granularity)[k] if line else 0
    committed = 0
    if line is not None:
        locs = _entity_locations(db, p.entity_id)
        for e in _people(db, p.entity_id).filter(Employee.is_active == True):  # noqa: E712
            if best_line(lines, e.department_id, e.location_id, e.designation) is line:
                committed += 1
        for c, dep in _offers(db, locs):
            if best_line(lines, dep, c.location_id, c.designation) is line:
                committed += 1
        for o, left in _open_requisitions(db, p.entity_id, exclude_id=r.id):
            if best_line(lines, o.department_id, o.location_id, o.designation) is line:
                committed += left
    room = planned - committed
    heads = r.headcount or 0
    over = heads if room <= 0 else max(0, heads - room)
    y, m = fy_months(p)[k]
    return {"plan_id": p.id, "version": p.version, "fy_label": fy_label(p), "line_id": line.id if line else None,
            "month": f"{y}-{m:02d}", "planned": planned, "committed": committed, "room": max(0, room),
            "over_by": over}


def over_plan_level(db: Session) -> dict:
    return settings_of(db)["over_plan"]


def over_plan_eligible(db: Session, r) -> set[int]:
    return eligible_ids(db, over_plan_level(db), r.entity_id, [r.department_id] if r.department_id else [])


def old_order(r) -> bool:
    """Sent before 48 B1: HR approved first and the extra level is the last one."""
    return bool(r.over_plan_by and r.first_approved_by)


def head_waiting(db: Session, r) -> bool:
    """48 B1: the business-head stage (budget and headcount) is next: over the plan, or the company asks for it on
    every requisition. HR's approval comes after it and is final."""
    if r.status != "pending":
        return False
    if old_order(r):
        return True
    return not r.head_approved_by and bool(r.over_plan_by or settings_of(db)["every_requisition"])


def _earlier_step(r) -> set[int]:
    return {r.first_approved_by} if r.first_approved_by else set()


def can_decide_over_plan(db: Session, user: Employee, r) -> bool:
    if not head_waiting(db, r):
        return False
    try:
        decide_over_plan(db, user, r)
    except HTTPException:
        return False
    return True


def decide_over_plan(db: Session, user: Employee, r) -> None:
    """The business-head stage of a requisition: is this person one of its approvers?"""
    _decider_ok(user, over_plan_eligible(db, r), r.raised_by, _earlier_step(r), "this requisition")


def notify_over_plan(db: Session, r, by: int | None) -> None:
    lv = over_plan_level(db)
    _notify(db, over_plan_eligible(db, r) - {by, r.raised_by},
            "Requisition over the headcount plan" if r.over_plan_by else "Requisition to approve",
            f"{r.number} {r.designation}: " + (f"over plan by {r.over_plan_by}, " if r.over_plan_by else "")
            + f"needs {lv['name']}", f"/hiring/requisitions?id={r.id}", by)


# ─────────────────────────────────────────────── plan vs actual

def _cost(rec) -> float:
    f = lambda v: float(v or 0)  # noqa: E731
    return (f(rec.gross_salary) + f(rec.employer_pf) + f(getattr(rec, "employer_esi", None))
            + f(rec.social_employer) + f(rec.lwf_employer))


def plan_vs_actual(db: Session, p: HeadcountPlan, as_of: date | None = None, by: str = "line") -> dict:
    """Plan against what is there: heads now (active, open requisitions, accepted offers, joiners this year) and
    the payroll cost to date against the budget, by line, department, site or for the company."""
    from app.models.payroll import PayrollRecord
    months = fy_months(p)
    first, last = date(*months[0], 1), date(*months[-1], 1)
    as_of = as_of or date.today()
    if as_of < first:
        as_of = first
    if as_of > last:
        as_of = date(*months[-1], 28)
    k = month_index(p, as_of)
    lines = list(p.lines)
    locs = _entity_locations(db, p.entity_id)
    rows: dict = {}

    def row_for(dep, loc, desig, line):
        key = ("L", line.id) if line is not None else ("U", dep, loc, (desig or "").strip().lower())
        if key not in rows:
            rows[key] = {"line_id": line.id if line else None, "in_plan": line is not None,
                         "department_id": line.department_id if line else dep,
                         "location_id": line.location_id if line else loc,
                         "designation": (line.designation if line else desig) or None,
                         "planned": 0, "planned_by_month": [0] * 12, "annual_budget": 0.0, "budget_to_date": 0.0,
                         "active": 0, "open_requisitions": 0, "accepted_offers": 0, "joiners": 0, "actual_cost": 0.0,
                         "cost_by_month": [0.0] * 12}
        return rows[key]

    for ln in lines:
        hc = monthly(ln, p.granularity)
        r = row_for(None, None, None, ln)
        r["planned"] = hc[k]
        r["planned_by_month"] = hc
        r["annual_budget"] = sum(hc) * (ln.ctc_monthly or 0)
        r["budget_to_date"] = sum(hc[:k + 1]) * (ln.ctc_monthly or 0)
        r["budget_by_month"] = [h * (ln.ctc_monthly or 0) for h in hc]

    people = _people(db, p.entity_id).all()
    where = {}
    for e in people:
        ln = best_line(lines, e.department_id, e.location_id, e.designation)
        where[e.id] = (e.department_id, e.location_id, e.designation, ln)
        if e.is_active:
            row_for(e.department_id, e.location_id, e.designation, ln)["active"] += 1
        jd = e.join_date.date() if isinstance(e.join_date, datetime) else e.join_date
        if jd and first <= jd <= as_of:
            row_for(e.department_id, e.location_id, e.designation, ln)["joiners"] += 1
    for o, left in _open_requisitions(db, p.entity_id):
        if left:
            ln = best_line(lines, o.department_id, o.location_id, o.designation)
            row_for(o.department_id, o.location_id, o.designation, ln)["open_requisitions"] += left
    for c, dep in _offers(db, locs):
        ln = best_line(lines, dep, c.location_id, c.designation)
        row_for(dep, c.location_id, c.designation, ln)["accepted_offers"] += 1
    keys = [y * 100 + m for y, m in months[:k + 1]]
    paid_by_month = [set() for _ in range(12)]
    cost_by_month = [0.0] * 12
    if where:
        recs = (db.query(PayrollRecord).filter(PayrollRecord.employee_id.in_(list(where)),
                                               (PayrollRecord.year * 100 + PayrollRecord.month).in_(keys)).all())
        for rec in recs:
            i = keys.index(rec.year * 100 + rec.month)
            dep, loc, desig, ln = where[rec.employee_id]
            row = row_for(dep, loc, desig, ln)
            c = _cost(rec)
            row["actual_cost"] += c
            row["cost_by_month"][i] += c
            cost_by_month[i] += c
            paid_by_month[i].add(rec.employee_id)

    depts = dict(db.query(Department.id, Department.name))
    loc_names = dict(db.query(Location.id, Location.name).execution_options(skip_scope=True))
    group = {"line": lambda r: (r["line_id"], r["department_id"], r["location_id"], r["designation"]),
             "department": lambda r: (r["department_id"],), "site": lambda r: (r["location_id"],),
             "entity": lambda r: ()}.get(by)
    if group is None:
        raise err("by", "By line, department, site or entity")
    sums = ("planned", "annual_budget", "budget_to_date", "active", "open_requisitions", "accepted_offers", "joiners",
            "actual_cost")
    out: dict = {}
    for r in rows.values():
        g = group(r)
        if g not in out:
            out[g] = {**{s: 0 for s in sums}, "in_plan": False,
                      "department_id": r["department_id"] if by in ("line", "department") else None,
                      "location_id": r["location_id"] if by in ("line", "site") else None,
                      "designation": r["designation"] if by == "line" else None, "line_id": r["line_id"] if by == "line" else None}
        for s in sums:
            out[g][s] += r[s]
        out[g]["in_plan"] = out[g]["in_plan"] or r["in_plan"]

    def finish(x: dict) -> dict:
        x["department"] = depts.get(x.get("department_id")) if x.get("department_id") else None
        x["location"] = loc_names.get(x.get("location_id")) if x.get("location_id") else None
        x["variance"] = x["planned"] - x["active"]
        x["projected"] = x["active"] + x["accepted_offers"] + x["open_requisitions"]
        x["over_plan"] = max(0, x["projected"] - x["planned"])
        for s in ("annual_budget", "budget_to_date", "actual_cost"):
            x[s] = round(x[s], 2)
        x["cost_variance"] = round(x["budget_to_date"] - x["actual_cost"], 2)
        x["budget_used_pct"] = round(x["actual_cost"] * 100 / x["annual_budget"], 1) if x["annual_budget"] else None
        return x

    out_rows = sorted((finish(x) for x in out.values()),
                      key=lambda x: (not x["in_plan"], x["department"] or "~", x["location"] or "~", x["designation"] or "~"))
    total = finish({**{s: sum(x[s] for x in out_rows) for s in sums}, "in_plan": True})
    total.pop("department"), total.pop("location")
    planned_m = [sum(monthly(ln, p.granularity)[i] for ln in lines) for i in range(12)]
    budget_m = [round(sum(monthly(ln, p.granularity)[i] * (ln.ctc_monthly or 0) for ln in lines), 2) for i in range(12)]
    series = [{"month": f"{MONTHS[m - 1]} {str(y)[-2:]}", "planned": planned_m[i], "budget": budget_m[i],
               "paid_heads": len(paid_by_month[i]) if i <= k else None,
               "actual_cost": round(cost_by_month[i], 2) if i <= k else None} for i, (y, m) in enumerate(months)]
    return {"plan_id": p.id, "version": p.version, "status": p.status, "fy_label": fy_label(p), "currency": p.currency,
            "as_of": as_of.isoformat(), "month": f"{MONTHS[months[k][1] - 1]} {months[k][0]}", "by": by,
            "rows": out_rows, "total": total, "series": series}


# ─────────────────────────────────────────────── Inbox and approval reminders

def inbox_items(db: Session, user: Employee) -> list[dict]:
    from app.services.inbox import _overdue
    if user.role not in ("admin", "manager") or hr_role_of(user) == "auditor":
        return []
    out = []
    for p in (db.query(HeadcountPlan).execution_options(skip_scope=True)
              .filter(HeadcountPlan.status == "submitted").order_by(HeadcountPlan.submitted_at).limit(100)):
        if not can_decide(db, user, p):
            continue
        appr = p.approval or {}
        since = appr.get("since")
        since_dt = datetime.fromisoformat(since.rstrip("Z")) if since else p.submitted_at
        lv = (appr.get("levels") or [{}])[appr.get("step") or 0]
        names = _names(db, [p.submitted_by])
        out.append({"kind": "headcount_plan", "id": p.id, "title": f"Headcount plan: {_what(db, p)}",
                    "subtitle": f"{lv.get('name', '')} step" + (f" · by {names.get(p.submitted_by)}" if p.submitted_by else ""),
                    "employee": None, "created_at": _iso(since_dt), "overdue": _overdue(since_dt),
                    "link": f"/manpower?plan={p.id}",
                    "actions": [{"action": "approve", "method": "POST", "path": f"/api/manpower/plans/{p.id}/approve",
                                 "needs_note": False, "label": "Approve"},
                                {"action": "reject", "method": "POST", "path": f"/api/manpower/plans/{p.id}/reject",
                                 "needs_note": True, "note_required": True, "label": "Reject"}]})
    return out


def pending_for_sla(db: Session):
    """(kind, id, employee, since, label, needs_hr, link) for the approval reminders (Phase 10 C)."""
    for p in db.query(HeadcountPlan).filter(HeadcountPlan.status == "submitted"):
        emp = db.get(Employee, p.submitted_by) if p.submitted_by else None
        since = (p.approval or {}).get("since")
        yield ("headcount_plan", p.id, emp, datetime.fromisoformat(since.rstrip("Z")) if since else p.submitted_at,
               f"headcount plan FY {fy_label(p)} v{p.version}", True, f"/manpower?plan={p.id}")
