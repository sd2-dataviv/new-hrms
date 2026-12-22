"""§56 C2: a company's own limits, set by the system root: active employees, sites and HR accounts.

  limits_of(e)          {"employees": n, "sites": n, "hr": n}; None = no limit
  set_limits(e, data)   saves them; a limit may be below today's count (nobody is removed)
  usage(db, e)          {key: {"used", "limit", "state"}}; state none | ok | near (90 %) | full | over
  room(db, eid)         how many more employees a company may have (the import's check step)
  warnings(db, user)    HR's banner: the companies they cover at 90 % or more
  install()             refuses a commit that adds an employee, site or HR account past a limit, on every path
                        (add, import, reactivate, a move to another company, a new HR Access)

Kept in legal_entities.rules["limits"]; the install's cloud plan limit (cloud_plan) still applies too.
"""
from __future__ import annotations

from sqlalchemy import event
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.employee import Employee
from app.models.location import Location
from app.models.org import HRScope, LegalEntity
from app.services import company_firstrun

KEYS = ("employees", "sites", "hr")
NOUNS = {"employees": ("employee", "employees"), "sites": ("site", "sites"), "hr": ("HR account", "HR accounts")}
LABELS = {"employees": "Employees", "sites": "Sites", "hr": "HR accounts"}
MAX = {"employees": 1_000_000, "sites": 10_000, "hr": 10_000}
_TOUCHED = "company_limits_touched"


def limits_of(e) -> dict:
    v = (e.rules or {}).get("limits") if e is not None else None
    v = v if isinstance(v, dict) else {}
    return {k: v[k] if isinstance(v.get(k), int) and v[k] > 0 else None for k in KEYS}


def set_limits(e, data: dict) -> dict:
    out = {}
    for k in KEYS:
        n = data.get(k)
        if n is not None and (not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= MAX[k]):
            raise ValueError(f"The {NOUNS[k][1]} limit must be a whole number from 1 to {MAX[k]}, or blank")
        if n is not None:
            out[k] = n
    rules = dict(e.rules or {})
    if out:
        rules["limits"] = out
    else:
        rules.pop("limits", None)
    e.rules = rules
    return limits_of(e)


# ─────────────────────────────────────────────────────────────── counts

def _scoped_ids(db: Session) -> set:
    return {i for (i,) in db.query(HRScope.employee_id).execution_options(skip_scope=True).distinct()}


def hr_ids(db: Session, e) -> set:
    """HR accounts of the company: those given its HR Access, and Group HR whose own site is in it."""
    active = db.query(Employee.id).execution_options(skip_scope=True).filter(
        Employee.role == "admin", Employee.is_active == True)                                  # noqa: E712
    scoped = {i for (i,) in active.join(HRScope, HRScope.employee_id == Employee.id).filter(HRScope.entity_id == e.id)}
    home = {i for (i,) in company_firstrun.people_of(db, e).filter(Employee.role == "admin").with_entities(Employee.id)}
    return scoped | (home - _scoped_ids(db))


def count(db: Session, e, key: str, sites: list | None = None) -> int:
    if key == "sites":
        return len(sites if sites is not None else company_firstrun.sites_of(db, e))
    if key == "hr":
        return len(hr_ids(db, e))
    return company_firstrun.people_of(db, e, sites).filter(Employee.role != "admin").count()


def state(used: int, limit: int | None) -> str:
    if not limit:
        return "none"
    if used > limit:
        return "over"
    if used == limit:
        return "full"
    return "near" if used * 10 >= limit * 9 else "ok"


def usage(db: Session, e) -> dict:
    lim, sites = limits_of(e), company_firstrun.sites_of(db, e)
    used = {k: count(db, e, k, sites) for k in KEYS}
    return {k: {"used": used[k], "limit": lim[k], "state": state(used[k], lim[k])} for k in KEYS}


def warnings(db: Session, user) -> list[dict]:
    """The limits at 90 % or more in the companies an HR account covers (Group HR: every active company)."""
    if user.role != "admin":
        return []
    ids = {i for (i,) in db.query(HRScope.entity_id).execution_options(skip_scope=True)
           .filter(HRScope.employee_id == user.id)}
    q = db.query(LegalEntity).execution_options(skip_scope=True).filter(LegalEntity.is_active == True)  # noqa: E712
    if ids:
        q = q.filter(LegalEntity.id.in_(ids))
    out = []
    for e in q.order_by(LegalEntity.name).all():
        if not any(limits_of(e).values()):
            continue
        for k, u in usage(db, e).items():
            if u["state"] in ("near", "full", "over"):
                out.append({"company_id": e.id, "company": e.name, "key": k, **u})
    return out


def room(db: Session, eid) -> tuple | None:
    """(company, how many more employees it may have) when it has an employee limit, else None."""
    e = db.get(LegalEntity, eid) if eid else None
    limit = limits_of(e)["employees"] if e is not None else None
    return (e, max(0, limit - count(db, e, "employees"))) if limit else None


def refusal_text(db: Session, e, key: str, limit: int) -> str:
    one = db.query(LegalEntity.id).execution_options(skip_scope=True).filter(
        LegalEntity.is_active == True).count() <= 1                                           # noqa: E712
    whose = "Your company's" if one else f"{e.name}'s"
    return f"{whose} limit is {limit} {NOUNS[key][0 if limit == 1 else 1]}. Ask your system admin to raise it."


# ─────────────────────────────────────────────────────────────── the check at commit

def home_id(db: Session, location_id) -> int | None:
    """The company of a person or site: their site's, else the default site's, else the default company."""
    from app.services import org_scope
    loc = db.get(Location, location_id) if location_id else None
    if loc is None:
        loc = db.query(Location).execution_options(skip_scope=True).filter(Location.is_default == True).first()  # noqa: E712
    if loc is not None and loc.entity_id:
        return loc.entity_id
    ent = org_scope.default_entity(db)
    return ent.id if ent is not None else None


_UNKNOWN = object()


def _old(attr):
    """The value before this change; _UNKNOWN when it was set before being loaded, None when not changed."""
    h = attr.history
    return h.deleted[0] if h.deleted else _UNKNOWN if h.added else None


def _moved(session: Session, st, now) -> bool:
    old = _old(st.location_id)
    return bool(st.location_id.history.added) and (old is _UNKNOWN or home_id(session, old) != home_id(session, now))


def _crossed(st, now) -> bool:
    """Made HR, or no longer HR (a change between employee and manager adds no one)."""
    old = _old(st.role)
    return old is _UNKNOWN or (old is not None and (old == "admin") != (now == "admin"))


def _after_flush(session: Session, _ctx) -> None:
    found = set()
    with session.no_autoflush:
        for o in session.new:
            if isinstance(o, Employee) and o.is_active is not False:
                found.add(("emp", o.id))
            elif isinstance(o, Location) and o.is_active is not False:
                found.add(("site", o.id))
            elif isinstance(o, HRScope):
                found.add(("scope", o.employee_id, o.entity_id))
        for o in session.dirty:
            if isinstance(o, Employee) and o.is_active:
                st = sa_inspect(o).attrs
                if _old(st.is_active) in (False, _UNKNOWN) or _crossed(st, o.role) or _moved(session, st, o.location_id):
                    found.add(("emp", o.id))
            elif isinstance(o, Location) and o.is_active:
                st = sa_inspect(o).attrs
                if _old(st.is_active) in (False, _UNKNOWN) or st.entity_id.history.added:
                    found.add(("site", o.id))
    if found:
        session.info.setdefault(_TOUCHED, set()).update(found)


def _needs(db: Session, touched: set) -> set:
    """(company id, key) to check for what this transaction added."""
    out = set()
    for t in touched:
        if t[0] == "site":
            loc = db.get(Location, t[1])
            if loc is not None and loc.is_active:
                out.add((home_id(db, loc.id), "sites"))
            continue
        emp = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == t[1]).first()
        if emp is None or not emp.is_active:
            continue
        if t[0] == "scope":
            if emp.role == "admin":
                out.add((t[2], "hr"))
        elif emp.role == "admin":
            ids = [i for (i,) in db.query(HRScope.entity_id).execution_options(skip_scope=True)
                   .filter(HRScope.employee_id == emp.id)]
            out.update((i, "hr") for i in (ids or [home_id(db, emp.location_id)]))
        else:
            out.add((home_id(db, emp.location_id), "employees"))
    return {x for x in out if x[0] is not None}


def check(db: Session, touched: set) -> None:
    limited = {e.id: e for e in db.query(LegalEntity).execution_options(skip_scope=True).all()
               if any(limits_of(e).values())}
    if not limited:
        return
    for eid, key in sorted(_needs(db, touched)):
        e = limited.get(eid)
        limit = limits_of(e)[key] if e is not None else None
        if limit and count(db, e, key) > limit:
            raise AppError(403, refusal_text(db, e, key, limit), "company_limit")


_WATCH = (Employee, Location, HRScope)


def _before_commit(session: Session) -> None:
    if not session.info.get(_TOUCHED) and not any(isinstance(o, _WATCH) for o in (*session.new, *session.dirty)):
        return
    session.flush()
    touched = session.info.get(_TOUCHED)
    if touched:
        with session.no_autoflush:
            check(session, touched)        # refused: kept, so a later commit of this transaction is refused too
        session.info.pop(_TOUCHED, None)


def _forget(session: Session, _tx=None) -> None:
    session.info.pop(_TOUCHED, None)


_installed = False


def _keep_old(*_args) -> None:
    """Listened with active_history: a change to an unloaded attribute still knows the value before it."""


def install() -> None:
    global _installed
    if not _installed:
        for attr in (Employee.is_active, Employee.role, Employee.location_id, Location.is_active, Location.entity_id):
            event.listen(attr, "set", _keep_old, active_history=True)
        event.listen(Session, "after_flush", _after_flush)
        event.listen(Session, "before_commit", _before_commit)
        event.listen(Session, "after_soft_rollback", _forget)
        _installed = True
