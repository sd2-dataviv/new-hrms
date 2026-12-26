"""
§74 (§66 phase 8): succession planning: critical roles, successor slates, talent reviews (ADR 0009).

Who:
  leadership      full HR, or a custom HR role with the Succession area (View reads, Change manages); the HR
                  scope's companies. Assistant, payroll officer and auditor: none.
  a manager       the roles they lead: in a department they head, or held by one of their direct reports. They
                  see those slates (never the 9-box) and propose successors; anyone else gets 403.
  the employee    nothing: no route returns their own succession status; nobody is told they are on a slate.

Readiness is only ever what a person chose (Ready Now / 1-2 Years / 3+ Years); nothing derives or defaults it.
In a talent review the 9-box of a released review cycle is shown beside it as input only, never copied.
Every view is audited (succession_viewed).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.permissions import area_level, hr_area_allowed, hr_role_of
from app.models.department import Department
from app.models.employee import Employee
from app.models.location import Location
from app.models.org import LegalEntity
from app.models.succession import (DECISION_KINDS, LEVELS, LIVE, READINESS, READINESS_LABELS, CriticalRole,
                                   Successor, TalentReview, TalentReviewDecision)

MAX_SLATES = 3                       # on more slates than this: a gap (over-reliance)
REVIEW_EVERY = timedelta(days=365)
OUTSIDE = "Outside your scope"


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _conflict(code: str, msg: str) -> HTTPException:
    return HTTPException(409, {"code": code, "message": msg})


def _audit(db: Session, action: str, user: Employee | None, details: dict, request=None, rid=None) -> None:
    from app.services.audit_service import log_action
    log_action(db, action, user.id if user else None, details, request=request, resource_type="succession",
               resource_id=rid)


def _today(db: Session) -> date:
    from app.services import location_service
    return location_service.now_in(location_service.FALLBACK_TIMEZONE).date()


# ─────────────────────────────────────────────────────────────── who may

def lead_level(user: Employee) -> str | None:
    """"change" / "view" for leadership, else None."""
    r = hr_role_of(user)
    if r == "full":
        return "change"
    if r == "custom":
        lv = area_level(user, "succession")
        return lv if lv in ("view", "change") else None
    return None


def headed(db: Session, user: Employee) -> set[int]:
    return {i for (i,) in db.query(Department.id).filter(Department.head_id == user.id)}


def _on_slate(db: Session, user: Employee, role: CriticalRole) -> bool:
    return (db.query(Successor.id).execution_options(skip_scope=True)
            .filter(Successor.role_id == role.id, Successor.employee_id == user.id, Successor.status.in_(LIVE))
            .first() is not None)


def leads(db: Session, user: Employee, role: CriticalRole, heads: set | None = None) -> bool:
    """A manager's reach: a department they head, or a holder who reports to them (direct reports only). Never a
    role they hold or whose slate they are on: nobody sees their own place in a plan."""
    if user.role not in ("manager", "admin") or role.holder_id == user.id or _on_slate(db, user, role):
        return False
    heads = headed(db, user) if heads is None else heads
    if role.department_id and role.department_id in heads:
        return True
    if role.holder_id and role.holder_id != user.id:
        mgr = (db.query(Employee.reporting_manager_id).execution_options(skip_scope=True)
               .filter(Employee.id == role.holder_id).scalar())
        return mgr == user.id
    return False


def _entities(db: Session) -> set | None:
    from app.services import org_scope
    return org_scope.visible_entity_ids(db)


def how(db: Session, user: Employee, role: CriticalRole) -> str | None:
    """"lead" (leadership in scope), "manager" (a role they lead) or None."""
    if lead_level(user):
        seen = _entities(db)
        if seen is None or role.entity_id in seen:
            return "lead"
    if leads(db, user, role):
        return "manager"
    return None


def require(db: Session, user: Employee, role: CriticalRole | None, change: bool = False) -> str:
    if role is None:
        raise HTTPException(404, "Role not found")
    h = how(db, user, role)
    if h is None:
        raise HTTPException(403, {"code": "not_your_role", "message": "This role is outside the teams you lead"})
    if change and (h != "lead" or lead_level(user) != "change"):
        raise HTTPException(403, {"code": "not_your_role", "message": "HR leadership changes succession plans"})
    return h


def require_lead(user: Employee, change: bool = False) -> None:
    lv = lead_level(user)
    if lv is None or (change and lv != "change"):
        raise HTTPException(403, "Succession is for HR leadership")


def can_open(db: Session, user: Employee) -> dict:
    """What the menu may show: leadership, or a manager who leads at least one active role."""
    lv = lead_level(user)
    led = 0
    if not lv and user.role in ("manager", "admin"):
        led = len(_led_roles(db, user))
    return {"lead": lv, "manager_roles": led, "open": bool(lv or led)}


def _led_roles(db: Session, user: Employee) -> list[CriticalRole]:
    heads = headed(db, user)
    reports = [i for (i,) in db.query(Employee.id).execution_options(skip_scope=True)
               .filter(Employee.reporting_manager_id == user.id, Employee.id != user.id)]
    if not heads and not reports:
        return []
    conds = []
    if heads:
        conds.append(CriticalRole.department_id.in_(heads))
    if reports:
        conds.append(CriticalRole.holder_id.in_(reports))
    rows = (db.query(CriticalRole).filter(CriticalRole.status == "active", or_(*conds))
            .order_by(CriticalRole.title).all())
    return [r for r in rows if r.holder_id != user.id and not _on_slate(db, user, r)]


# ─────────────────────────────────────────────────────────────── views

def _names(db: Session) -> dict:
    return {"sites": {i: n for i, n in db.query(Location.id, Location.name).execution_options(skip_scope=True)},
            "entities": {i: n for i, n in db.query(LegalEntity.id, LegalEntity.name)
                         .execution_options(skip_scope=True)},
            "departments": {i: n for i, n in db.query(Department.id, Department.name)}}


def _people_names(db: Session, ids) -> dict:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {i: n for i, n in db.query(Employee.id, Employee.name).execution_options(skip_scope=True)
            .filter(Employee.id.in_(ids))}


def _seen_ids(db: Session) -> set | None:
    """The people a scoped HR may see by name (None: everyone)."""
    from app.services import org_scope
    scope = org_scope.current(db)
    return scope.employee_ids if scope is not None else None


def _load(db: Session, roles) -> tuple[dict, dict]:
    """Every slate row of these roles and the people in them, whatever the HR scope (the gaps count everyone)."""
    ids = [r.id for r in roles]
    rows = (db.query(Successor).execution_options(skip_scope=True).filter(Successor.role_id.in_(ids or [0]))
            .order_by(Successor.sort, Successor.id).all())
    slates: dict[int, list] = {}
    for s in rows:
        slates.setdefault(s.role_id, []).append(s)
    want = {r.holder_id for r in roles if r.holder_id} | {s.employee_id for s in rows}
    people = {e.id: e for e in db.query(Employee).execution_options(skip_scope=True)
              .filter(Employee.id.in_(want or {0}))}
    return slates, people


def _person(e: Employee | None, names: dict, seen: set | None = None) -> dict | None:
    if e is None:
        return None
    if seen is not None and e.id not in seen:
        return {"id": None, "name": OUTSIDE, "outside": True}
    return {"id": e.id, "name": e.name, "code": e.employee_code, "designation": e.designation,
            "department": e.department, "site": names["sites"].get(e.location_id)}


def holder_facts(db: Session, e: Employee | None, today: date, retirement: bool = False) -> list[str]:
    """What HR already sees elsewhere about the holder leaving. The retirement day (from the date of birth) only
    for leadership who may see personal details; never the age or the date of birth itself."""
    if e is None:
        return []
    out = []
    if not e.is_active or e.employment_status == "exited":
        out.append("Has left")
    elif e.employment_status == "notice":
        out.append("On notice" + (f": last day {e.last_working_day:%d %b %Y}" if e.last_working_day else ""))
    elif e.last_working_day:
        out.append(f"Last day {e.last_working_day:%d %b %Y}")
    if retirement and e.is_active and e.date_of_birth:
        from app.services import exit_playbooks, exits
        age = exits.retirement_age_for(db, e)
        if age:
            born = e.date_of_birth.date() if isinstance(e.date_of_birth, datetime) else e.date_of_birth
            day = exit_playbooks.retirement_day(born, age)
            if today <= day <= today + REVIEW_EVERY:
                out.append(f"Retirement due {day:%d %b %Y}")
    return out


def _sees_retirement(db: Session, user: Employee, h: str, holder: Employee | None) -> bool:
    if h != "lead" or holder is None:
        return False
    from app.services import field_security
    return field_security.can_see(db, user, "date_of_birth", holder.id)


def _slate(db: Session, role: CriticalRole) -> list[Successor]:
    return (db.query(Successor).execution_options(skip_scope=True).filter(Successor.role_id == role.id)
            .order_by(Successor.sort, Successor.id).all()) if role.id else []


def _successor_flag(e: Employee | None) -> str | None:
    if e is None:
        return None
    if not e.is_active or e.employment_status == "exited":
        return "Left" + (f" on {e.last_working_day:%d %b %Y}" if e.last_working_day else "")
    if e.employment_status == "notice":
        return "On notice" + (f": last day {e.last_working_day:%d %b %Y}" if e.last_working_day else "")
    return None


def _slates_of(db: Session, ids) -> dict:
    """{employee id: number of approved places on active roles' slates}, whatever the HR scope."""
    ids = {i for i in ids if i}
    if not ids:
        return {}
    out = {}
    for (i,) in (db.query(Successor.employee_id).execution_options(skip_scope=True)
                 .join(CriticalRole, CriticalRole.id == Successor.role_id)
                 .filter(Successor.employee_id.in_(ids), Successor.status == "approved",
                         CriticalRole.status == "active")):
        out[i] = out.get(i, 0) + 1
    return out


def gaps(db: Session, role: CriticalRole, today: date, slate: list, people: dict, counts: dict,
         seen: set | None = None, retirement: bool = False) -> list[dict]:
    def name(e):
        return e.name if seen is None or e.id in seen else "A successor outside your scope"
    out = []
    holder = people.get(role.holder_id)
    if role.holder_id is None:
        out.append({"code": "vacant", "text": "No holder: the role is empty"})
    else:
        facts = holder_facts(db, holder, today, retirement)
        if facts:
            out.append({"code": "holder_leaving", "text": f"The holder is leaving ({'; '.join(facts)})"})
    live = [s for s in slate if s.status == "approved"]
    active = []
    for s in live:
        e = people.get(s.employee_id)
        flag = _successor_flag(e)
        if flag and e is not None:
            out.append({"code": "successor_left", "text": f"{name(e)}: {flag.lower()}"})
        elif e is not None:
            active.append(s)
    if not active:
        out.append({"code": "no_successor", "text": "No successor named"})
    elif not any(s.readiness == "ready_now" for s in active):
        out.append({"code": "no_ready_now", "text": "No successor is ready now"})
    for s in active:
        if counts.get(s.employee_id, 0) > MAX_SLATES:
            out.append({"code": "over_relied", "text": f"{name(people[s.employee_id])} is a successor on "
                                                       f"{counts[s.employee_id]} roles"})
    last = role.reviewed_at or role.created_at
    if last and datetime.utcnow() - last > REVIEW_EVERY:
        out.append({"code": "not_reviewed", "text": "Not reviewed for 12 months"})
    return out


def successor_view(s: Successor, people: dict, who: dict, names: dict, seen: set | None) -> dict:
    e = people.get(s.employee_id)
    return {"id": s.id, "employee": _person(e, names, seen) or {"id": None, "name": OUTSIDE, "outside": True},
            "readiness": s.readiness, "readiness_label": READINESS_LABELS.get(s.readiness, s.readiness),
            "sort": s.sort, "development": s.development, "status": s.status, "flag": _successor_flag(e),
            "proposed_by": who.get(s.proposed_by), "proposed_at": s.proposed_at.isoformat() if s.proposed_at else None,
            "decided_by": who.get(s.decided_by), "decided_at": s.decided_at.isoformat() if s.decided_at else None,
            "decision_note": s.decision_note}


class _Ctx:
    """What the views of several roles share: names, today, the slates and people (scope-free), the counts."""

    def __init__(self, db: Session, roles):
        self.names, self.today = _names(db), _today(db)
        self.slates, self.people = _load(db, roles)
        self.counts = _slates_of(db, [s.employee_id for rows in self.slates.values() for s in rows
                                      if s.status == "approved"])
        self.seen = _seen_ids(db)


def role_view(db: Session, user: Employee, role: CriticalRole, h: str, ctx: _Ctx | None = None) -> dict:
    ctx = ctx or _Ctx(db, [role])
    slate = ctx.slates.get(role.id, [])
    shown = [s for s in slate if s.status in LIVE]
    who = _people_names(db, [role.owner_id, *(x for s in shown for x in (s.proposed_by, s.decided_by))])
    holder = ctx.people.get(role.holder_id)
    retire = _sees_retirement(db, user, h, holder)
    return {"id": role.id, "entity_id": role.entity_id, "entity": ctx.names["entities"].get(role.entity_id),
            "title": role.title, "department_id": role.department_id,
            "department": ctx.names["departments"].get(role.department_id), "location_id": role.location_id,
            "site": ctx.names["sites"].get(role.location_id),
            "holder": _person(holder, ctx.names, ctx.seen),
            "holder_facts": holder_facts(db, holder, ctx.today, retire), "why": role.why, "impact": role.impact,
            "risk": role.risk, "risk_note": role.risk_note, "owner_id": role.owner_id,
            "owner": who.get(role.owner_id), "status": role.status, "retired_reason": role.retired_reason,
            "reviewed_at": role.reviewed_at.isoformat() if role.reviewed_at else None,
            "successors": [successor_view(s, ctx.people, who, ctx.names, ctx.seen) for s in shown
                           if s.status == "approved"],
            "proposals": [successor_view(s, ctx.people, who, ctx.names, ctx.seen) for s in shown
                          if s.status == "proposed"],
            "gaps": gaps(db, role, ctx.today, slate, ctx.people, ctx.counts, ctx.seen, retire),
            "can": {"manage": h == "lead" and lead_level(user) == "change",
                    "propose": h == "manager" or lead_level(user) == "change"}}


def visible_roles(db: Session, user: Employee, status: str = "active") -> tuple[str, list[CriticalRole]]:
    if lead_level(user):
        q = db.query(CriticalRole)
        seen = _entities(db)
        if seen is not None:
            q = q.filter(CriticalRole.entity_id.in_(seen or {0}))
        if status != "all":
            q = q.filter(CriticalRole.status == status)
        return "lead", q.order_by(CriticalRole.title, CriticalRole.id).all()
    rows = _led_roles(db, user)
    if not rows and user.role not in ("manager", "admin"):
        raise HTTPException(403, "Succession is for HR leadership and the managers of critical roles")
    return "manager", rows


def roles(db: Session, user: Employee, status: str = "active", request=None) -> dict:
    h, rows = visible_roles(db, user, status)
    ctx = _Ctx(db, rows)
    out = [role_view(db, user, r, h, ctx) for r in rows]
    _audit(db, "succession_viewed", user, {"what": "roles", "count": len(out), "as": h}, request)
    return {"as": h, "can_manage": h == "lead" and lead_level(user) == "change", "roles": out}


def role(db: Session, user: Employee, role_id: int, request=None) -> dict:
    r = db.get(CriticalRole, role_id)
    h = require(db, user, r)
    out = role_view(db, user, r, h)
    _audit(db, "succession_viewed", user, {"what": "slate", "role_id": r.id, "as": h}, request, r.id)
    return out


def summary(db: Session, user: Employee, request=None) -> dict:
    require_lead(user)
    _, rows = visible_roles(db, user)
    ctx = _Ctx(db, rows)
    by_gap: dict[str, int] = {}
    named = ready = 0
    for r in rows:
        g = gaps(db, r, ctx.today, ctx.slates.get(r.id, []), ctx.people, ctx.counts, ctx.seen)
        for x in g:
            by_gap[x["code"]] = by_gap.get(x["code"], 0) + 1
        codes = {x["code"] for x in g}
        named += "no_successor" not in codes
        ready += "no_successor" not in codes and "no_ready_now" not in codes
    _audit(db, "succession_viewed", user, {"what": "summary", "count": len(rows)}, request)
    return {"roles": len(rows), "with_successor": named, "with_ready_now": ready, "gaps": by_gap,
            "coverage_pct": round(named / len(rows) * 100) if rows else None}


# ─────────────────────────────────────────────────────────────── roles

def _level(v, field: str) -> str:
    if v not in LEVELS:
        raise _err(field, "High, medium or low")
    return v


def save_role(db: Session, user: Employee, data: dict, r: CriticalRole | None = None, request=None) -> CriticalRole:
    require_lead(user, change=True)
    if r is not None:
        require(db, user, r, change=True)
    title = (data.get("title") if "title" in data else (r.title if r else "")) or ""
    title = title.strip()
    if len(title) < 2:
        raise _err("title", "The job title of the role")
    entity_id = data.get("entity_id", r.entity_id if r else None)
    if not entity_id or db.query(LegalEntity.id).execution_options(skip_scope=True).filter(
            LegalEntity.id == entity_id).first() is None:
        raise _err("entity_id", "Choose the company")
    seen = _entities(db)
    if seen is not None and entity_id not in seen:
        raise _err("entity_id", "That company is outside the ones you manage")
    dept = data.get("department_id", r.department_id if r else None)
    if dept and db.query(Department.id).filter(Department.id == dept).first() is None:
        raise _err("department_id", "No such department")
    loc = data.get("location_id", r.location_id if r else None)
    if loc and db.query(Location.id).execution_options(skip_scope=True).filter(Location.id == loc).first() is None:
        raise _err("location_id", "No such site")
    holder = data.get("holder_id", r.holder_id if r else None)
    if holder:
        e = db.query(Employee).filter(Employee.id == holder).first()
        if e is None or not e.is_active:
            raise _err("holder_id", "Choose an active person (or leave the role vacant)")
    owner = data.get("owner_id", r.owner_id if r else None)
    if owner and db.query(Employee.id).filter(Employee.id == owner, Employee.is_active == True).first() is None:  # noqa: E712
        raise _err("owner_id", "Choose an active person")
    impact = _level(data.get("impact", r.impact if r else "high"), "impact")
    risk = _level(data.get("risk", r.risk if r else "medium"), "risk")
    risk_note = (data.get("risk_note", r.risk_note if r else None) or "").strip() or None
    if risk == "high" and not risk_note:
        raise _err("risk_note", "Say why the risk of loss is high")
    why = (data.get("why", r.why if r else None) or "").strip() or None
    before = _role_audit(r) if r is not None else None
    if r is None:
        r = CriticalRole(created_by=user.id)
        db.add(r)
    if holder and any(s.employee_id == holder and s.status in LIVE for s in _slate(db, r)):
        raise _conflict("holder_not_successor", "That person is on this role's slate: remove them first")
    r.entity_id, r.title, r.department_id, r.location_id = entity_id, title[:100], dept or None, loc or None
    r.holder_id, r.owner_id, r.impact, r.risk = holder or None, owner or None, impact, risk
    r.risk_note, r.why = (risk_note or None) and risk_note[:300], (why or None) and why[:500]
    db.commit()
    after = _role_audit(r)
    _audit(db, "critical_role_saved", user, {"role_id": r.id, "new": before is None,
                                             "fields": sorted(k for k in after if (before or {}).get(k) != after[k])},
           request, r.id)
    return r


def _role_audit(r: CriticalRole) -> dict:
    return {"title": r.title, "entity_id": r.entity_id, "department_id": r.department_id, "location_id": r.location_id,
            "holder_id": r.holder_id, "impact": r.impact, "risk": r.risk, "owner_id": r.owner_id, "status": r.status}


def retire_role(db: Session, user: Employee, r: CriticalRole, reason: str | None, request=None) -> CriticalRole:
    require(db, user, r, change=True)
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise _err("reason", "Say why the role is no longer critical")
    if r.status == "retired":
        raise _conflict("already_retired", "This role is already retired")
    r.status, r.retired_reason = "retired", reason[:300]
    db.commit()
    _audit(db, "critical_role_retired", user, {"role_id": r.id}, request, r.id)
    return r


# ─────────────────────────────────────────────────────────────── successors

def _readiness(v) -> str:
    if v not in READINESS:
        raise _err("readiness", "Ready Now, 1-2 Years or 3+ Years")
    return v


def add_successor(db: Session, user: Employee, r: CriticalRole, employee_id: int | None, readiness,
                  note: str | None = None, development: str | None = None, request=None,
                  review: TalentReview | None = None) -> Successor:
    h = require(db, user, r)
    if h == "lead" and lead_level(user) != "change":
        raise HTTPException(403, "Your HR role lets you see succession plans, not change them")
    if r.status != "active":
        raise _conflict("role_retired", "This role is retired")
    readiness = _readiness(readiness)
    e = db.query(Employee).filter(Employee.id == employee_id).first() if employee_id else None
    if e is None:
        raise _err("employee_id", "Choose a person")
    if not e.is_active or e.employment_status == "exited":
        raise _conflict("not_active", f"{e.name} is not active")
    if e.id == user.id:
        raise HTTPException(403, {"code": "own_place", "message": "Someone else decides about your own place"})
    if e.id == r.holder_id:
        raise _conflict("holder_not_successor", f"{e.name} holds this role")
    slate = _slate(db, r)
    if any(s.employee_id == e.id and s.status in LIVE for s in slate):
        raise _conflict("already_on_slate", f"{e.name} is already on this slate")
    note = (note or "").strip()
    if h == "manager" and len(note) < 5:
        raise _err("note", "Say why you propose them")
    now = datetime.utcnow()
    s = Successor(role=r, employee_id=e.id, readiness=readiness, development=(development or "").strip()[:1000] or None,
                  sort=1 + max([x.sort for x in slate if x.status in LIVE] or [0]),
                  status="approved" if h == "lead" else "proposed", proposed_by=user.id, proposed_at=now,
                  decision_note=note[:500] or None)
    if h == "lead":
        s.decided_by, s.decided_at = user.id, now
    db.add(s)
    db.commit()
    _audit(db, "successor_added" if h == "lead" else "successor_proposed", user,
           {"role_id": r.id, "successor_id": s.id, "review_id": review.id if review else None}, request, r.id)
    if h == "manager":
        _tell_leadership(db, r, user, e)
    return s


def _tell_leadership(db: Session, r: CriticalRole, by: Employee, e: Employee) -> None:
    from app.services.notification_service import notify
    for hid in _leadership_ids(db, r):
        if hid == by.id:
            continue
        notify(db, hid, title="Successor proposed", category="task", link=f"/succession/roles/{r.id}",
               message=f"{by.name} proposed a successor for {r.title}.", commit=False)
    db.commit()


def _leadership_ids(db: Session, r: CriticalRole) -> list[int]:
    from app.models.org import HRScope
    out = []
    for u in (db.query(Employee).execution_options(skip_scope=True)
              .filter(Employee.role == "admin", Employee.is_active == True).all()):  # noqa: E712
        if lead_level(u) != "change":
            continue
        ents = {i for (i,) in db.query(HRScope.entity_id).execution_options(skip_scope=True)
                .filter(HRScope.employee_id == u.id)}
        if not ents or r.entity_id in ents:
            out.append(u.id)
    return out


def _successor(db: Session, user: Employee, sid: int) -> Successor:
    s = db.query(Successor).execution_options(skip_scope=True).filter(Successor.id == sid).first()
    if s is None:
        raise HTTPException(404, "Successor not found")
    require(db, user, s.role, change=True)
    if s.employee_id == user.id:
        raise HTTPException(403, {"code": "own_place", "message": "Someone else decides about your own place"})
    return s


def update_successor(db: Session, user: Employee, sid: int, data: dict, request=None,
                     review: TalentReview | None = None) -> Successor:
    s = _successor(db, user, sid)
    if s.status not in LIVE:
        raise _conflict("not_live", "This person is no longer on the slate")
    changed = {}
    if "readiness" in data and data["readiness"] != s.readiness:
        note = (data.get("note") or "").strip()
        if len(note) < 5:
            raise _err("note", "Say why the readiness changes")
        changed["readiness"] = (s.readiness, _readiness(data["readiness"]))
        s.readiness = data["readiness"]
        s.decision_note = note[:500]
    if "development" in data:
        s.development = (data.get("development") or "").strip()[:1000] or None
        changed["development"] = True
    if data.get("move") in ("up", "down"):                       # swap with the neighbour, then number 1..n
        live = sorted((x for x in _slate(db, s.role) if x.status == s.status), key=lambda x: (x.sort, x.id))
        i = next(n for n, x in enumerate(live) if x.id == s.id)
        j = i - 1 if data["move"] == "up" else i + 1
        if 0 <= j < len(live):
            live[i], live[j] = live[j], live[i]
        for n, x in enumerate(live, 1):
            x.sort = n
    db.commit()
    if "readiness" in changed:
        _audit(db, "successor_readiness_changed", user,
               {"role_id": s.role_id, "successor_id": s.id, "review_id": review.id if review else None},
               request, s.role_id)
    return s


def accept(db: Session, user: Employee, sid: int, readiness=None, note: str | None = None, request=None) -> Successor:
    s = _successor(db, user, sid)
    if s.status != "proposed":
        raise _conflict("not_proposed", "Only a proposal is accepted")
    if readiness is not None:
        s.readiness = _readiness(readiness)
    s.status, s.decided_by, s.decided_at = "approved", user.id, datetime.utcnow()
    if (note or "").strip():
        s.decision_note = note.strip()[:500]
    db.commit()
    _audit(db, "successor_accepted", user, {"role_id": s.role_id, "successor_id": s.id}, request, s.role_id)
    return s


def decline(db: Session, user: Employee, sid: int, note: str | None = None, request=None) -> Successor:
    s = _successor(db, user, sid)
    if s.status != "proposed":
        raise _conflict("not_proposed", "Only a proposal is declined")
    note = (note or "").strip()
    if len(note) < 5:
        raise _err("note", "Say why: the manager sees it")
    s.status, s.decided_by, s.decided_at, s.decision_note = "declined", user.id, datetime.utcnow(), note[:500]
    db.commit()
    _audit(db, "successor_declined", user, {"role_id": s.role_id, "successor_id": s.id}, request, s.role_id)
    return s


def remove(db: Session, user: Employee, sid: int, reason: str | None, request=None,
           review: TalentReview | None = None) -> Successor:
    s = _successor(db, user, sid)
    if s.status not in LIVE:
        raise _conflict("not_live", "This person is no longer on the slate")
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise _err("reason", "Say why they leave the slate")
    s.status, s.removed_reason, s.decided_by, s.decided_at = "removed", reason[:300], user.id, datetime.utcnow()
    db.commit()
    _audit(db, "successor_removed", user, {"role_id": s.role_id, "successor_id": s.id,
                                           "review_id": review.id if review else None}, request, s.role_id)
    return s


def options(db: Session, user: Employee) -> dict:
    """What the role and review forms choose from (leadership's companies; no other area needed)."""
    require_lead(user)
    from app.models.performance import ReviewCycle
    seen = _entities(db)
    ents = [{"id": i, "name": n} for i, n in db.query(LegalEntity.id, LegalEntity.name).execution_options(skip_scope=True)
            .filter(LegalEntity.is_active == True).order_by(LegalEntity.name)  # noqa: E712
            if seen is None or i in seen]
    ids = {e["id"] for e in ents}
    sites = [{"id": x.id, "name": x.name, "entity_id": x.entity_id}
             for x in db.query(Location).execution_options(skip_scope=True).filter(Location.is_active == True)  # noqa: E712
             .order_by(Location.name) if x.entity_id is None or x.entity_id in ids]
    depts = [{"id": i, "name": n} for i, n in db.query(Department.id, Department.name)
             .filter(Department.is_active == True).order_by(Department.name)]  # noqa: E712
    cycles = [{"id": c.id, "name": c.name, "status": c.status, "period_end": c.period_end.isoformat()}
              for c in db.query(ReviewCycle).filter(ReviewCycle.status.in_(("released", "closed")))
              .order_by(ReviewCycle.period_end.desc()).limit(20)]
    return {"entities": ents, "sites": sites, "departments": depts, "cycles": cycles,
            "readiness": [{"key": k, "label": READINESS_LABELS[k]} for k in READINESS],
            "levels": list(LEVELS), "can_manage": lead_level(user) == "change"}


def people(db: Session, user: Employee, q: str | None) -> list[dict]:
    """Active people to name: name, code, job, department and site only (nothing personal)."""
    if not lead_level(user) and not _led_roles(db, user):
        raise HTTPException(403, "Succession is for HR leadership and the managers of critical roles")
    q = (q or "").strip()
    if len(q) < 2:
        return []
    like = f"%{q}%"
    names = _names(db)
    rows = (db.query(Employee).filter(Employee.is_active == True,  # noqa: E712
                                      or_(Employee.name.ilike(like), Employee.employee_code.ilike(like),
                                          Employee.designation.ilike(like)))
            .order_by(Employee.name).limit(20).all())
    return [_person(e, names) for e in rows]


# ─────────────────────────────────────────────────────────────── talent reviews

def latest_cycle(db: Session):
    from app.models.performance import ReviewCycle
    return (db.query(ReviewCycle).filter(ReviewCycle.status.in_(("released", "closed")))
            .order_by(ReviewCycle.period_end.desc(), ReviewCycle.id.desc()).first())


def nine_box(db: Session, cycle_id: int | None, ids) -> dict:
    """{employee id: the 9-box of the review cycle (or each person's latest released one)}: input only."""
    from app.models.performance import ReviewCycle, ReviewForm
    from app.services import performance
    ids = {i for i in ids if i}
    if not ids:
        return {}
    q = (db.query(ReviewForm, ReviewCycle).join(ReviewCycle, ReviewCycle.id == ReviewForm.cycle_id)
         .filter(ReviewForm.employee_id.in_(ids), ReviewForm.status.in_(performance.DONE),
                 ReviewCycle.status.in_(("released", "closed"))))
    if cycle_id:
        q = q.filter(ReviewCycle.id == cycle_id)
    out = {}
    for f, c in q.order_by(ReviewCycle.period_end, ReviewCycle.id).all():
        rating = f.final_rating
        band = performance._band(rating, performance.scale_max(f.template)) if rating is not None else None
        if not f.potential and not band:
            continue
        out[f.employee_id] = {"cycle_id": c.id, "cycle": c.name, "potential": f.potential, "performance": band,
                              "rating": rating, "box": f"{f.potential}-{band}" if f.potential and band else None,
                              "label": " · ".join(x for x in (
                                  f"{f.potential.capitalize()} potential" if f.potential else None,
                                  f"{band.capitalize()} performance" if band else None) if x)}
    return out


def _review(db: Session, user: Employee, rid: int) -> TalentReview:
    require_lead(user)
    rv = db.get(TalentReview, rid)
    if rv is None:
        raise HTTPException(404, "Review not found")
    seen = _entities(db)
    if seen is not None and rv.entity_id not in seen:
        raise HTTPException(404, "Review not found")
    return rv


def reviews(db: Session, user: Employee) -> list[dict]:
    require_lead(user)
    q = db.query(TalentReview)
    seen = _entities(db)
    if seen is not None:
        q = q.filter(TalentReview.entity_id.in_(seen or {0}))
    people_ = _people_names(db, [r.owner_id for r in q])
    return [{"id": r.id, "name": r.name, "held_on": r.held_on.isoformat(), "status": r.status,
             "roles": len(r.role_ids or []), "decisions": len(r.decisions), "owner": people_.get(r.owner_id)}
            for r in q.order_by(TalentReview.held_on.desc(), TalentReview.id.desc()).all()]


def create_review(db: Session, user: Employee, data: dict, request=None) -> TalentReview:
    require_lead(user, change=True)
    name = (data.get("name") or "").strip()
    if len(name) < 3:
        raise _err("name", "Name the review")
    entity_id = data.get("entity_id")
    seen = _entities(db)
    if seen is not None and (not entity_id or entity_id not in seen):
        raise _err("entity_id", "Choose one of your companies")
    depts = [int(d) for d in data.get("department_ids") or []]
    _, rows = visible_roles(db, user)
    pool = [r for r in rows if (not entity_id or r.entity_id == entity_id)
            and (not depts or r.department_id in depts)]
    ids = data.get("role_ids")
    if ids:
        allowed = {r.id for r in rows}
        bad = [i for i in ids if i not in allowed]
        if bad:
            raise _err("role_ids", "Some roles are not yours to review")
        role_ids = [int(i) for i in ids]
    else:
        role_ids = [r.id for r in pool]
    if not role_ids:
        raise _err("role_ids", "No critical roles to review here")
    cycle_id = data.get("review_cycle_id")
    if cycle_id is None:
        c = latest_cycle(db)
        cycle_id = c.id if c is not None else None
    held = data.get("held_on")
    held = date.fromisoformat(held) if isinstance(held, str) else (held or _today(db))
    rv = TalentReview(name=name[:120], entity_id=entity_id or None, department_ids=depts, role_ids=role_ids,
                      review_cycle_id=cycle_id, held_on=held, owner_id=data.get("owner_id") or user.id,
                      notes=(data.get("notes") or "").strip() or None, created_by=user.id)
    db.add(rv)
    db.commit()
    _audit(db, "talent_review_saved", user, {"review_id": rv.id, "roles": len(role_ids), "cycle_id": cycle_id},
           request)
    return rv


def review_view(db: Session, user: Employee, rid: int, request=None) -> dict:
    rv = _review(db, user, rid)
    rows = db.query(CriticalRole).filter(CriticalRole.id.in_(rv.role_ids or [0])).order_by(CriticalRole.title).all()
    ctx = _Ctx(db, rows)
    names = ctx.names
    show_input = hr_area_allowed(user, "performance")
    live = {r.id: [s for s in ctx.slates.get(r.id, []) if s.status in LIVE] for r in rows}
    seen = ctx.seen
    people_ids = [r.holder_id for r in rows] + [s.employee_id for ss in live.values() for s in ss]
    boxes = nine_box(db, rv.review_cycle_id, [i for i in people_ids if seen is None or i in seen]) if show_input else {}
    out_roles = []
    for r in rows:
        v = role_view(db, user, r, "lead", ctx)
        v["input"] = {"holder": boxes.get(r.holder_id),
                      "successors": {str(s.id): boxes.get(s.employee_id) for s in live[r.id]}} if show_input else None
        out_roles.append(v)
    from app.models.performance import ReviewCycle
    cyc = db.get(ReviewCycle, rv.review_cycle_id) if rv.review_cycle_id else None
    people_ = _people_names(db, [rv.owner_id, *(d.decided_by for d in rv.decisions),
                                 *(d.employee_id for d in rv.decisions)])
    _audit(db, "succession_viewed", user, {"what": "talent_review", "review_id": rv.id}, request, rv.id)
    return {"id": rv.id, "name": rv.name, "held_on": rv.held_on.isoformat(), "status": rv.status,
            "entity": names["entities"].get(rv.entity_id),
            "departments": [names["departments"].get(d) for d in rv.department_ids or []],
            "cycle": {"id": cyc.id, "name": cyc.name} if cyc else None, "owner": people_.get(rv.owner_id),
            "notes": rv.notes, "input_shown": show_input,
            "input_note": None if show_input else "Needs Performance access to see the 9-box input",
            "roles": out_roles,
            "decisions": [{"id": d.id, "role_id": d.role_id, "kind": d.kind, "employee": people_.get(d.employee_id),
                           "from": d.from_value, "to": d.to_value, "note": d.note,
                           "by": people_.get(d.decided_by), "at": d.decided_at.isoformat()} for d in rv.decisions],
            "can_decide": rv.status == "open" and lead_level(user) == "change"}


def decide(db: Session, user: Employee, rid: int, data: dict, request=None) -> TalentReviewDecision:
    rv = _review(db, user, rid)
    require_lead(user, change=True)
    if rv.status != "open":
        raise _conflict("review_closed", "This review is closed")
    role_id = data.get("role_id")
    if role_id not in (rv.role_ids or []):
        raise _err("role_id", "A role of this review")
    r = db.get(CriticalRole, role_id)
    require(db, user, r, change=True)
    kind = data.get("kind")
    if kind not in DECISION_KINDS:
        raise _err("kind", "Readiness, added, removed, risk or note")
    note = (data.get("note") or "").strip()
    d = TalentReviewDecision(review_id=rv.id, role_id=r.id, kind=kind, decided_by=user.id)
    if kind == "readiness":
        s = _successor(db, user, data.get("successor_id") or 0)
        if s.role_id != r.id:
            raise _err("successor_id", "A successor of this role")
        d.successor_id, d.employee_id, d.from_value = s.id, s.employee_id, s.readiness
        update_successor(db, user, s.id, {"readiness": data.get("to"), "note": note or "Talent review decision"},
                         request, rv)
        d.to_value = s.readiness
    elif kind == "added":
        s = add_successor(db, user, r, data.get("employee_id"), data.get("to"), note or None, None, request, rv)
        d.successor_id, d.employee_id, d.to_value = s.id, s.employee_id, s.readiness
    elif kind == "removed":
        s = _successor(db, user, data.get("successor_id") or 0)
        if s.role_id != r.id:
            raise _err("successor_id", "A successor of this role")
        remove(db, user, s.id, note, request, rv)
        d.successor_id, d.employee_id, d.from_value = s.id, s.employee_id, s.readiness
    elif kind == "risk":
        to = _level(data.get("to"), "to")
        if to == "high" and not note:
            raise _err("note", "Say why the risk of loss is high")
        d.from_value, d.to_value = r.risk, to
        r.risk = to
        if note:
            r.risk_note = note[:300]
    else:
        if len(note) < 3:
            raise _err("note", "Write the note")
    d.note = note[:500] or None
    r.reviewed_at = datetime.utcnow()
    db.add(d)
    db.commit()
    _audit(db, "talent_review_decision", user, {"review_id": rv.id, "role_id": r.id, "kind": kind,
                                                "decision_id": d.id}, request, rv.id)
    return d


def close_review(db: Session, user: Employee, rid: int, request=None) -> TalentReview:
    rv = _review(db, user, rid)
    require_lead(user, change=True)
    if rv.status != "open":
        raise _conflict("review_closed", "This review is closed")
    rv.status, rv.closed_by, rv.closed_at = "closed", user.id, datetime.utcnow()
    db.commit()
    _audit(db, "talent_review_closed", user, {"review_id": rv.id}, request, rv.id)
    return rv


def minutes_book(db: Session, user: Employee, rid: int, request=None) -> tuple[str, bytes]:
    from app.services.excel import Book
    v = review_view(db, user, rid, request)
    book = Book()
    rows = []
    for r in v["roles"]:
        succ = "; ".join(f"{s['employee']['name']} ({s['readiness_label']})" for s in r["successors"]) or "None"
        rows.append([r["title"], r["department"] or "", (r["holder"] or {}).get("name") or "Vacant", succ,
                     "; ".join(g["text"] for g in r["gaps"])])
    book.sheet("Roles", ["Role", "Department", "Holder", "Successors", "Gaps"], rows,
               note=f"{v['name']}, {v['held_on']}. Restricted: succession data.")
    titles = {r["id"]: r["title"] for r in v["roles"]}
    book.sheet("Decisions", ["Role", "Decision", "Person", "From", "To", "Note", "By", "At"],
               [[titles.get(d["role_id"], ""), d["kind"], d["employee"] or "", d["from"] or "", d["to"] or "",
                 d["note"] or "", d["by"] or "", d["at"][:16]] for d in v["decisions"]])
    return v["name"], book.bytes()


# ─────────────────────────────────────────────────────────────── Inbox

def inbox_items(db: Session, user: Employee) -> list[dict]:
    if lead_level(user) != "change":
        return []
    from app.services.inbox import _iso, _overdue
    q = (db.query(Successor).join(CriticalRole, CriticalRole.id == Successor.role_id)
         .filter(Successor.status == "proposed", CriticalRole.status == "active"))
    seen = _entities(db)
    if seen is not None:
        q = q.filter(CriticalRole.entity_id.in_(seen or {0}))
    rows = q.order_by(Successor.proposed_at).limit(100).all()
    who = _people_names(db, [s.proposed_by for s in rows])
    out = []
    for s in rows:
        if s.employee_id == user.id:
            continue
        out.append({"kind": "successor_proposed", "id": s.id,
                    "title": f"Successor proposed: {s.role.title}",
                    "subtitle": f"{READINESS_LABELS.get(s.readiness, s.readiness)}"
                                + (f" · by {who.get(s.proposed_by)}" if s.proposed_by else ""),
                    "employee": None, "created_at": _iso(s.proposed_at), "overdue": _overdue(s.proposed_at),
                    "link": f"/succession/roles/{s.role_id}", "actions": []})
    return out


def on_anonymised(db: Session, employee_id: int) -> int:
    """Retention: a person's slate rows go when their record is anonymised."""
    n = db.query(Successor).filter(Successor.employee_id == employee_id).delete(synchronize_session=False)
    db.query(CriticalRole).filter(CriticalRole.holder_id == employee_id).update({CriticalRole.holder_id: None},
                                                                               synchronize_session=False)
    return n
