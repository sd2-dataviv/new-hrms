"""
§74 (§66 phase 8): effective-dated employment history (ADR 0008).

  install()               every flush: a change to a kept field of any Employee, whoever writes it (profile edit,
                          job change, exits, probation, internships, hire, import, SCIM, System Console), adds one
                          EmploymentEvent per person, merged within a transaction. Writers are not edited.
  dated(db, emp_id, day, source, ref_type, ref_id, by)   this person's changes in this transaction take that date
                          (job_changes.apply passes a job change's effective date)
  live_events(db, ids)    the events not replaced, per person
  state_on(evs, day)      the values on a day (None before the first event); a person whose last day is `day` is
                          still on the rolls
  state_at_end(evs, day)  the same at the end of the day: a leaving dated the next day already counts
  fold order              as written (seq): a back-dated change wins from its date on; a correction keeps its place
  history(db, emp)        the History screen; correct(...) an audited correction; reconcile(db) the daily check

On the rolls ("employed") = active and not exited. Effective dates nobody gives: leaving = the day after the last
day (last working day, else the end of an internship, else today); hire = the joining day; rejoining = the new
joining day; confirmation = the confirmation day; a change within 24 hours of a new joiner's hire being recorded
(the rest of their details) = the joining day; anything else = the day it is written, in the site's time zone.
People written outside the app (seed.py, scripts) get their first entry from the daily check, also run at start.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import event
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.workforce import KEYS, TRACKED, EmploymentEvent

log = logging.getLogger(__name__)

_DATED = "employment_history_dated"        # session.info: {employee id: (day, source, ref_type, ref_id, by)}
_TX = "employment_history_tx"              # session.info: {Employee object: [events written in this transaction]}
_ENT = "employment_history_entity"         # session.info: {location id: entity id}
_DEPT = "employment_history_dept"          # session.info: {department id: name}
ACTOR = "actor_id"                         # session.info: who is signed in (dependencies.get_current_user)
OFF = "employment_history_off"             # session.info flag: record nothing (tests of the rebuild)
_UNKNOWN = object()
HIRE_WINDOW = timedelta(hours=24)
NEW_JOINER_DAYS = 31
INTERNSHIP_ENDED = ("completed", "ended_early")
DEFAULTS = {"employment_type": "full_time", "employment_status": "confirmed", "is_active": True}
TYPES = ("full_time", "part_time", "contract", "intern")
STATUSES = ("probation", "confirmed", "notice", "exited")
KIND_LABELS = {"hire": "Joined", "change": "Job change", "status": "Status change", "type": "Employment type",
               "leave": "Left", "rehire": "Rejoined", "correction": "Correction"}
SOURCE_LABELS = {"auto": "Profile", "job_change": "Job change", "exit": "Exit", "probation": "Probation",
                 "hire": "Hire", "backfill": "Rebuilt from records", "correction": "Correction by HR",
                 "reconcile": "Daily check"}
KEY_LABELS = {"entity_id": "Company", "location_id": "Site", "division_id": "Division", "department_id": "Department",
              "department": "Department", "designation": "Designation", "grade_id": "Pay grade",
              "reporting_manager_id": "Reports to", "employment_type": "Employment type",
              "employment_status": "Status", "employed": "On the rolls"}


def _same(a, b) -> bool:
    a = None if a == "" else a
    b = None if b == "" else b
    return a == b


def _day(v) -> date | None:
    if v is None:
        return None
    return v.date() if isinstance(v, datetime) else v


def today_for(session: Session, emp: Employee) -> date:
    from app.services import location_service
    loc = location_service.location_for(session, emp)
    return location_service.now_in(loc.timezone if loc else location_service.FALLBACK_TIMEZONE).date()


def employed_of(is_active, status) -> bool:
    return is_active is not False and (status or "confirmed") != "exited"


# ─────────────────────────────────────────────────────────────── values

def entity_for(session: Session, location_id) -> int | None:
    """The company of a site (the default site's, else the default company, when there is none)."""
    cache = session.info.setdefault(_ENT, {})
    if location_id in cache:
        return cache[location_id]
    from app.models.location import Location
    from app.services import org_scope
    loc = None
    if location_id:
        loc = session.query(Location).execution_options(skip_scope=True).filter(Location.id == location_id).first()
    if loc is None:
        loc = (session.query(Location).execution_options(skip_scope=True)
               .filter(Location.is_default == True).first())  # noqa: E712
    if loc is not None and loc.entity_id:
        out = loc.entity_id
    else:
        ent = org_scope.default_entity(session)
        out = ent.id if ent is not None else None
    cache[location_id] = out
    return out


def _dept_name(session: Session, department_id):
    if not department_id:
        return None
    cache = session.info.setdefault(_DEPT, {})
    if department_id not in cache:
        from app.models.department import Department
        d = (session.query(Department.name).execution_options(skip_scope=True)
             .filter(Department.id == department_id).first())
        cache[department_id] = d[0] if d else None
    return cache[department_id]


def _field(emp: Employee, f: str):
    v = getattr(emp, f)
    return DEFAULTS[f] if v is None and f in DEFAULTS else v


def keys_of(session: Session, raw: dict, dept_name=None) -> dict:
    """All TRACKED employee fields → all event KEYS."""
    return {"entity_id": entity_for(session, raw.get("location_id")), "location_id": raw.get("location_id"),
            "division_id": raw.get("division_id"), "department_id": raw.get("department_id"),
            "department": _dept_name(session, raw.get("department_id")) or (dept_name if raw.get("department_id")
                                                                           else None),
            "designation": raw.get("designation"), "grade_id": raw.get("grade_id"),
            "reporting_manager_id": raw.get("reporting_manager_id"),
            "employment_type": raw.get("employment_type") or DEFAULTS["employment_type"],
            "employment_status": raw.get("employment_status") or DEFAULTS["employment_status"],
            "employed": employed_of(raw.get("is_active"), raw.get("employment_status"))}


def snapshot(session: Session, emp: Employee) -> dict:
    """The person's kept values now (all KEYS)."""
    return keys_of(session, {f: _field(emp, f) for f in TRACKED}, emp.department)


# ─────────────────────────────────────────────────────────────── the listener

def dated(session: Session, employee_id: int, day: date, source: str, ref_type: str | None = None,
          ref_id: int | None = None, by: int | None = None) -> None:
    session.info.setdefault(_DATED, {})[employee_id] = (day, source, ref_type, ref_id, by)


def root_of(ev) -> int | None:
    """The first entry of a chain of replacements (a correction takes its place in the fold)."""
    if ev.ref_type == "employment_event" and ev.ref_id and ev.source in ("correction", "reconcile"):
        return ev.ref_id
    return ev.id


def _has_events(session: Session, emp: Employee) -> bool:
    if session.info.get(_TX, {}).get(emp):
        return True
    return session.query(EmploymentEvent.id).execution_options(skip_scope=True).filter(
        EmploymentEvent.employee_id == emp.id).first() is not None


def _kind(after: dict, before: dict | None) -> str:
    if "employed" in after and before is not None and before.get("employed") != after["employed"]:
        return "rehire" if after["employed"] else "leave"
    keys = set(after) - {"entity_id", "department"}
    if keys == {"employment_type"}:
        return "type"
    if keys == {"employment_status"}:
        return "status"
    return "change"


def last_day(session: Session, emp: Employee) -> date:
    """A leaver's last day: their last working day, else the end of an internship that ended, else today."""
    lwd = _day(emp.last_working_day)
    if lwd:
        return lwd
    from app.models.internship import Internship
    ends = [i.actual_end for i in list(session.identity_map.values())
            if isinstance(i, Internship) and i.employee_id == emp.id and i.status in INTERNSHIP_ENDED and i.actual_end]
    if not ends:
        ends = [d for (d,) in session.query(Internship.actual_end).execution_options(skip_scope=True)
                .filter(Internship.employee_id == emp.id, Internship.status.in_(INTERNSHIP_ENDED),
                        Internship.actual_end.isnot(None))]
    joined = _day(emp.join_date)
    ends = [d for d in ends if not joined or d >= joined]
    return max(ends) if ends else today_for(session, emp)


def _recent_hire(session: Session, emp: Employee):
    """A new joiner's hire (or rejoining) recorded live in the last 24 hours, their joining day within a month of
    it: their details are still being typed. Not someone joined long ago and added now (an import at go-live)."""
    ev = (session.query(EmploymentEvent).execution_options(skip_scope=True)
          .filter(EmploymentEvent.employee_id == emp.id, EmploymentEvent.replaced_by_id.is_(None),
                  EmploymentEvent.kind.in_(("hire", "rehire")), EmploymentEvent.source == "hire")
          .order_by(EmploymentEvent.id.desc()).first())
    if ev is None or not ev.recorded_at or datetime.utcnow() - ev.recorded_at > HIRE_WINDOW:
        return None
    return ev if abs((ev.recorded_at.date() - ev.effective_date).days) <= NEW_JOINER_DAYS else None


def _when(session: Session, emp: Employee, before: dict, after: dict, join_changed: bool) -> tuple:
    """(effective date, source, ref_type, ref_id, by) for this person's change."""
    actor = session.info.get(ACTOR)
    hint = session.info.get(_DATED, {}).get(emp.id)
    if hint is not None:
        return hint[:4] + (hint[4] or actor,)
    if before.get("employed") is True and after.get("employed") is False:
        return (last_day(session, emp) + timedelta(days=1), "exit", None, None, actor)
    if before.get("employed") is False and after.get("employed") is True:
        joined = _day(emp.join_date) if join_changed else None
        return (joined or today_for(session, emp), "hire", None, None, actor)
    status = after.get("employment_status")
    source = ("probation" if status in ("probation", "confirmed") else "exit" if status == "notice" else "auto")
    recent = _recent_hire(session, emp)
    if recent is not None:
        return (recent.effective_date, source, None, None, actor)
    if status == "confirmed" and emp.confirmed_on:
        return (_day(emp.confirmed_on), source, None, None, actor)
    return (today_for(session, emp), source, None, None, actor)


def _write(session: Session, emp: Employee, day: date, source: str, ref_type, ref_id, by, after: dict,
           before: dict | None, kind: str | None = None) -> EmploymentEvent | None:
    tx = session.info.setdefault(_TX, {})
    mine = tx.setdefault(emp, [])
    leaving = (before or {}).get("employed") is True and after.get("employed") is False
    hire = next((e for e in reversed(mine) if e.kind in ("hire", "rehire")), None)
    if hire is not None and not leaving and kind is None:
        # the rest of a joiner's details, written in the transaction that made (or brought back) them
        if hire.before is not None:
            hire.before = {**{k: (before or {}).get(k) for k in after}, **hire.before}
        hire.after = {**(hire.after or {}), **after}
        return hire
    prev = mine[-1] if mine else None
    if prev is not None and kind is None and not leaving and prev.kind not in ("hire", "rehire", "leave") \
            and prev.effective_date == day and prev.source == source and prev.ref_id == ref_id:
        merged_before = {**(before or {}), **(prev.before or {})}
        merged_after = {**(prev.after or {}), **after}
        keep = {k: v for k, v in merged_after.items() if not _same(merged_before.get(k, _UNKNOWN), v)}
        prev.after = keep or merged_after
        prev.before = {k: merged_before.get(k) for k in prev.after}
        prev.kind = _kind(prev.after, prev.before)
        return prev
    ev = EmploymentEvent(employee=emp, effective_date=day, kind=kind or _kind(after, before), after=after,
                         before=before, source=source, ref_type=ref_type, ref_id=ref_id, recorded_by=by,
                         recorded_at=datetime.utcnow())
    session.add(ev)
    mine.append(ev)
    return ev


def _hire(session: Session, emp: Employee) -> None:
    day = _day(emp.join_date) or today_for(session, emp)
    hint = session.info.get(_DATED, {}).get(emp.id)
    by = (hint[4] if hint else None) or session.info.get(ACTOR)
    _write(session, emp, day, "hire", None, None, by, snapshot(session, emp), None, kind="hire")


def _joining_day_moved(session: Session, emp: Employee, old_join, new_join) -> None:
    """The joining day was corrected on the profile: the entry dated on the old joining day moves with it."""
    new, old = _day(new_join), _day(old_join)
    if new is None:
        return
    hire = next((e for e in reversed(session.info.get(_TX, {}).get(emp, [])) if e.kind in ("hire", "rehire")),
                None)
    if hire is not None:
        hire.effective_date = new
        return
    rows = [e for e in session.query(EmploymentEvent).execution_options(skip_scope=True)
            .filter(EmploymentEvent.employee_id == emp.id, EmploymentEvent.replaced_by_id.is_(None),
                    EmploymentEvent.kind.in_(("hire", "rehire"))).all() if e.effective_date == old]
    if rows and old != new:
        _replace(session, max(rows, key=seq), new, "correction", "Joining day changed on the profile",
                 session.info.get(ACTOR))


def _replace(session: Session, old: EmploymentEvent, day: date, source: str, note: str, by) -> EmploymentEvent:
    ev = EmploymentEvent(employee_id=old.employee_id, effective_date=day, kind=old.kind, after=old.after,
                         before=old.before, source=source, ref_type="employment_event", ref_id=root_of(old),
                         note=note[:300], recorded_by=by, recorded_at=datetime.utcnow())
    session.add(ev)
    old.replaced_by, old.replaced_at = ev, datetime.utcnow()
    return ev


def _change(session: Session, emp: Employee) -> None:
    st = sa_inspect(emp).attrs
    olds, unknown = {}, []
    for f in TRACKED:
        h = st[f].history
        if not h.added:
            continue
        if h.deleted:
            olds[f] = h.deleted[0]
        else:
            unknown.append(f)
    jh = st.join_date.history
    join_changed = bool(jh.added) and not (jh.deleted and _day(jh.deleted[0]) == _day(emp.join_date))
    if not olds and not unknown and not join_changed:
        return
    if unknown:                                       # set before being loaded: read the stored value
        cols = [getattr(Employee, f) for f in unknown]
        row = session.query(*cols).execution_options(skip_scope=True).filter(Employee.id == emp.id).first()
        olds.update(dict(zip(unknown, row or [None] * len(unknown))))
    new_raw = {f: _field(emp, f) for f in TRACKED}
    old_raw = {**new_raw, **{f: (DEFAULTS[f] if v is None and f in DEFAULTS else v) for f, v in olds.items()}}
    before_k, after_k = keys_of(session, old_raw, emp.department), keys_of(session, new_raw, emp.department)
    diff = [k for k in KEYS if not _same(before_k[k], after_k[k]) and k != "department"]
    if "department_id" in diff:
        diff.append("department")
    old_join = _day(jh.deleted[0]) if join_changed and jh.deleted else None
    if not diff:
        if join_changed:
            _joining_day_moved(session, emp, old_join, emp.join_date)
        return
    before, after = {k: before_k[k] for k in diff}, {k: after_k[k] for k in diff}
    if not _has_events(session, emp):                 # no history yet: the state before this change first
        start = old_join if join_changed else _day(emp.join_date)
        _write(session, emp, start or today_for(session, emp), "reconcile", None, None, None, before_k, None,
               kind="hire")
        session.info[_TX][emp] = []                   # not a joiner's details: the change is its own entry
    day, source, ref_type, ref_id, by = _when(session, emp, before, after, join_changed)
    _write(session, emp, day, source, ref_type, ref_id, by, after, before)
    if join_changed and not ("employed" in after and after["employed"]):
        _joining_day_moved(session, emp, old_join, emp.join_date)


def _before_flush(session: Session, _ctx, _instances) -> None:
    if session.info.get(OFF):
        return
    new = [o for o in session.new if isinstance(o, Employee)]
    dirty = [o for o in session.dirty if isinstance(o, Employee) and o not in session.deleted]
    if not new and not dirty:
        return
    with session.no_autoflush:
        for emp in new:
            _hire(session, emp)
        for emp in dirty:
            _change(session, emp)


def _forget(session: Session, *_args) -> None:
    for k in (_DATED, _TX, _ENT, _DEPT):
        session.info.pop(k, None)


def _keep_old(*_args) -> None:
    """Listened with active_history: a change to an unloaded attribute still knows the value before it."""


_installed = False


def install() -> None:
    global _installed
    if not _installed:
        for f in (*TRACKED, "join_date"):
            event.listen(getattr(Employee, f), "set", _keep_old, active_history=True)
        event.listen(Session, "before_flush", _before_flush)
        event.listen(Session, "after_commit", _forget)
        event.listen(Session, "after_soft_rollback", _forget)
        _installed = True


# ─────────────────────────────────────────────────────────────── the fold

def live_events(db: Session, employee_ids=None, scoped: bool = True) -> dict[int, list[EmploymentEvent]]:
    """The events not replaced, per person, in fold order (day, then as written). `scoped`: the HR's scope."""
    q = db.query(EmploymentEvent).filter(EmploymentEvent.replaced_by_id.is_(None))
    if not scoped:
        q = q.execution_options(skip_scope=True)
    if employee_ids is not None:
        q = q.filter(EmploymentEvent.employee_id.in_(list(employee_ids) or [0]))
    out: dict[int, list[EmploymentEvent]] = {}
    for ev in q.order_by(EmploymentEvent.employee_id, EmploymentEvent.effective_date, EmploymentEvent.id):
        out.setdefault(ev.employee_id, []).append(ev)
    return out


def is_leaving(ev) -> bool:
    return (ev.after or {}).get("employed") is False


def count_day(ev) -> date:
    """The day an event counts in a period: a leaving on the last working day (the day before it is dated)."""
    return ev.effective_date - timedelta(days=1) if is_leaving(ev) else ev.effective_date


def seq(ev) -> int:
    """Fold order: as written, so a back-dated change wins over older entries from its date on; a replacement takes
    the place of the entry it replaced (ref_id is the first entry of a chain of corrections)."""
    r = root_of(ev)
    return r if r is not None else 10 ** 12


def fold(evs, until=None) -> dict | None:
    """The values from the events `until` keeps; for each key the one written last wins."""
    state = None
    for ev in sorted((e for e in evs if until is None or until(e)), key=seq):
        state = {**(state or {k: None for k in KEYS}), **(ev.after or {})}
    return state


def state_on(evs, day: date) -> dict | None:
    return fold(evs, lambda ev: ev.effective_date <= day)


def state_at_end(evs, day: date) -> dict | None:
    return fold(evs, lambda ev: count_day(ev) <= day)


# ─────────────────────────────────────────────────────────────── the History screen

def _names(db: Session, evs) -> dict:
    from app.models.department import Department
    from app.models.job import PayGrade
    from app.models.location import Location
    from app.models.org import Division, LegalEntity
    ids = {k: set() for k in ("entity_id", "location_id", "division_id", "department_id", "grade_id",
                              "reporting_manager_id")}
    for ev in evs:
        for part in (ev.after or {}, ev.before or {}):
            for k in ids:
                if part.get(k):
                    ids[k].add(part[k])
    def look(model, keyset, attr="name"):
        if not keyset:
            return {}
        return {r.id: getattr(r, attr) for r in db.query(model).execution_options(skip_scope=True)
                .filter(model.id.in_(keyset))}
    return {"entity_id": look(LegalEntity, ids["entity_id"]), "location_id": look(Location, ids["location_id"]),
            "division_id": look(Division, ids["division_id"]), "department_id": look(Department, ids["department_id"]),
            "grade_id": look(PayGrade, ids["grade_id"]), "reporting_manager_id": look(Employee, ids["reporting_manager_id"])}


def text_of(key: str, v, names: dict, snap: dict | None = None):
    if v is None:
        return None
    if key == "employed":
        return "Yes" if v else "No"
    if key in ("employment_type", "employment_status"):
        return str(v).replace("_", " ").capitalize()
    if key == "department_id":
        return names.get(key, {}).get(v) or (snap or {}).get("department") or f"#{v}"
    if key in names:
        return names[key].get(v) or f"#{v}"
    return str(v)


def entry_view(ev: EmploymentEvent, names: dict) -> dict:
    after, before = ev.after or {}, ev.before or {}
    lines = []
    for k in KEYS:
        if k not in after or k in ("department",):
            continue
        lines.append({"key": k, "label": KEY_LABELS[k], "from": text_of(k, before.get(k), names, before),
                      "to": text_of(k, after.get(k), names, after)})
    return {"id": ev.id, "effective_date": ev.effective_date.isoformat(), "kind": ev.kind,
            "kind_label": KIND_LABELS.get(ev.kind, ev.kind), "source": ev.source,
            "source_label": SOURCE_LABELS.get(ev.source, ev.source), "ref_type": ev.ref_type, "ref_id": ev.ref_id,
            "note": ev.note, "changes": lines, "recorded_at": ev.recorded_at.isoformat() if ev.recorded_at else None,
            "replaced": ev.replaced_by_id is not None, "replaced_by_id": ev.replaced_by_id}


def history(db: Session, emp: Employee) -> dict:
    rows = (db.query(EmploymentEvent).filter(EmploymentEvent.employee_id == emp.id)
            .order_by(EmploymentEvent.effective_date.desc(), EmploymentEvent.id.desc()).all())
    names = _names(db, rows)
    live = sorted([r for r in rows if r.replaced_by_id is None], key=lambda r: (r.effective_date, r.id))
    now = state_on(live, today_for(db, emp))
    return {"employee": {"id": emp.id, "name": emp.name, "code": emp.employee_code},
            "today": {k: text_of(k, v, names, now) for k, v in (now or {}).items() if k != "department"},
            "entries": [entry_view(r, names) for r in rows]}


# ─────────────────────────────────────────────────────────────── corrections

def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _clean(db: Session, values: dict | None) -> dict:
    from app.models.department import Department
    from app.models.job import PayGrade
    from app.models.location import Location
    from app.models.org import Division
    out = {}
    for k, v in (values or {}).items():
        if k not in KEYS or k in ("entity_id", "department"):
            continue
        v = None if v == "" else v
        model = {"location_id": Location, "division_id": Division, "department_id": Department,
                 "grade_id": PayGrade, "reporting_manager_id": Employee}.get(k)
        if model is not None and v is not None:
            if db.query(model.id).execution_options(skip_scope=True).filter(model.id == int(v)).first() is None:
                raise _err(k, f"No such {KEY_LABELS[k].lower()}")
            v = int(v)
        if k == "employment_type" and v not in TYPES:
            raise _err(k, "Full time, part time, contract or intern")
        if k == "employment_status" and v not in STATUSES:
            raise _err(k, "Probation, confirmed, notice or exited")
        if k == "employed":
            v = bool(v)
        if k == "designation" and v is not None:
            v = str(v).strip()[:100] or None
        out[k] = v
    if "location_id" in out:
        out["entity_id"] = entity_for(db, out["location_id"])
    if "department_id" in out:
        out["department"] = _dept_name(db, out["department_id"])
    return out


def correct(db: Session, user: Employee, ev: EmploymentEvent, effective_date: date | None = None,
            values: dict | None = None, reason: str | None = None, request=None) -> EmploymentEvent:
    """HR's correction of one entry: the old one stays (replaced), a new one takes its place. Today's values must
    not change: those are changed on the profile."""
    reason = (reason or "").strip()
    if len(reason) < 10:
        raise _err("reason", "Say why (at least 10 characters): it is kept with the correction")
    if ev.replaced_by_id is not None:
        raise HTTPException(409, "This entry was already corrected: correct the newer one")
    emp = db.get(Employee, ev.employee_id)
    today = today_for(db, emp)
    day = effective_date or ev.effective_date
    if day > today + timedelta(days=366) or (emp.join_date is None and day > today):
        raise _err("effective_date", "Within a year from today")
    changes = _clean(db, values)
    if not changes and day == ev.effective_date:
        raise _err("values", "Nothing changed")
    evs = live_events(db, [emp.id], scoped=False).get(emp.id, [])
    now_before = state_on(evs, today)
    new_after = {**(ev.after or {}), **changes}
    root = root_of(ev)
    new = EmploymentEvent(employee_id=emp.id, effective_date=day, kind=ev.kind, after=new_after, before=ev.before,
                          source="correction", ref_type="employment_event", ref_id=root, note=reason[:300],
                          recorded_by=user.id, recorded_at=datetime.utcnow())
    trial = [e for e in evs if e.id != ev.id] + [new]
    now_after = state_on(trial, today)
    diff = [k for k in KEYS if (now_before or {}).get(k) != (now_after or {}).get(k)]
    if diff:
        raise HTTPException(409, {"code": "changes_today", "message": "This would change today's values ("
                                  + ", ".join(KEY_LABELS[k] for k in diff) + "): change the profile instead"})
    db.add(new)
    db.flush()
    ev.replaced_by_id, ev.replaced_at = new.id, datetime.utcnow()
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "employment_history_corrected", user.id,
               {"employee_id": emp.id, "entry_id": ev.id, "new_entry_id": new.id,
                "before": {"effective_date": ev.effective_date.isoformat(), "values": ev.after},
                "after": {"effective_date": day.isoformat(), "values": new_after}, "reason": reason[:300]},
               request=request, resource_type="employee", resource_id=emp.id)
    return new


NEEDS = {"No known last working day": "leaving", "No known joining day": "joining"}


def needs_date(db: Session) -> list[dict]:
    """People the rebuild could not date: leavers with no known last working day, people with no joining day."""
    rows = (db.query(EmploymentEvent).filter(EmploymentEvent.replaced_by_id.is_(None),
                                             EmploymentEvent.source == "backfill", EmploymentEvent.note.isnot(None))
            .order_by(EmploymentEvent.effective_date.desc()).all())
    rows = [r for r in rows if any((r.note or "").startswith(k) for k in NEEDS)]
    people = {e.id: e for e in db.query(Employee).filter(Employee.id.in_({r.employee_id for r in rows} or {0}))}
    return [{"entry_id": r.id, "employee_id": r.employee_id, "name": people[r.employee_id].name,
             "code": people[r.employee_id].employee_code, "effective_date": r.effective_date.isoformat(),
             "needs": next(v for k, v in NEEDS.items() if (r.note or "").startswith(k)), "note": r.note}
            for r in rows if r.employee_id in people]


# ─────────────────────────────────────────────────────────────── the daily check

def reconcile(db: Session) -> int:
    """Each employee row against the history (a write that bypassed the ORM): a different value becomes an event
    today; a joining day that differs from the hire entry moves the entry."""
    db.info[OFF] = True                                # writes here are events, not employee changes
    try:
        people = db.query(Employee).execution_options(skip_scope=True).all()
        evs = live_events(db, scoped=False)
        fixed = 0
        for emp in people:
            mine = evs.get(emp.id, [])
            now = snapshot(db, emp)
            day = today_for(db, emp)
            if not mine:
                db.add(EmploymentEvent(employee_id=emp.id, effective_date=_day(emp.join_date) or day, kind="hire",
                                       after=now, before=None, source="reconcile", recorded_at=datetime.utcnow(),
                                       note="No history: started from today's values"))
                fixed += 1
                continue
            then = fold(mine) or {}                    # the latest values (a leaving dated after today included)
            diff = {k: now[k] for k in KEYS if not _same(then.get(k), now.get(k)) and k != "department"}
            if "department_id" in diff:
                diff["department"] = now.get("department")
            if diff:
                before = {k: then.get(k) for k in diff}
                db.add(EmploymentEvent(employee_id=emp.id, effective_date=day, kind=_kind(diff, before), after=diff,
                                       before=before, source="reconcile", recorded_at=datetime.utcnow(),
                                       note="Found by the daily check"))
                fixed += 1
            joined = _day(emp.join_date)
            hires = [e for e in mine if e.kind == "hire"]
            if joined and now["employed"] and len(hires) == 1 and not any(e.kind == "rehire" for e in mine) \
                    and hires[0].effective_date != joined:      # one stint: its hire is on the joining day
                _replace(db, hires[0], joined, "reconcile", "Joining day differs from the profile: moved", None)
                fixed += 1
        if fixed:
            db.commit()
    finally:
        db.info.pop(OFF, None)
    if fixed:
        log.warning("employment history: %s difference(s) found by the daily check", fixed)
        from app.services.audit_service import log_action
        log_action(db, "employment_history_reconciled", None, {"count": fixed})
    return fixed
