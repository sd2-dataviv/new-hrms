"""
§77 (§66 phase 11): policies a joiner reads and accepts on the join link, before Day 1.

  for_candidate(c)     published policies that need an acknowledgement and fit the joiner (company, site, department),
                       each with the version they accepted, if any; none while the setting is off
  acknowledge(c, p)    "I have read and accept this policy", kept in the pre-boarding data (like the consent)
  at_hire(c, emp)      on Day 1 each acceptance of the current version becomes the employee's PolicyAck (its time)
  summary(c)           {total, acknowledged}: shown to HR beside the readiness; it never blocks Ready to Join
"""
from datetime import datetime
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.models.candidate import Candidate
from app.models.employee import Employee
from app.models.hr_policy import HRPolicy, PolicyAck

SETTING = "policies"                 # on / off in the pre-boarding settings (default on)


def enabled(db: Session) -> bool:
    from app.services import preboarding
    return preboarding.settings_of(db).get(SETTING, True) is not False


def _stand_in(db: Session, c: Candidate):
    """The joiner as the policy audience check sees a person (`Candidate.department` is a name)."""
    from app.models.department import Department
    dept = None
    if c.department:
        dept = (db.query(Department.id).filter(Department.name.ilike(c.department.strip())).scalar())
    return SimpleNamespace(id=0, role="employee", location_id=c.location_id, location=c.location,
                           department_id=dept, division_id=None)


def _policies(db: Session, c: Candidate, even_off: bool = False) -> list[HRPolicy]:
    from app.services import vault
    if not even_off and not enabled(db):
        return []
    who = _stand_in(db, c)
    rows = (db.query(HRPolicy).filter(HRPolicy.is_active == True, HRPolicy.require_ack == True,  # noqa: E712
                                      HRPolicy.published_at.isnot(None)).order_by(HRPolicy.policy_name).all())
    return [p for p in rows if vault._audience_ok(db, p, who)]


def _acks(db: Session, c: Candidate) -> dict:
    from app.services import preboarding
    pb = preboarding.get(db, c, create=False)
    return dict(((pb.data or {}).get("policies") or {})) if pb is not None else {}


def for_candidate(db: Session, c: Candidate) -> list[dict]:
    acks = _acks(db, c)
    out = []
    for p in _policies(db, c):
        a = acks.get(str(p.id)) or {}
        current = a.get("version") == p.version
        out.append({"id": p.id, "name": p.policy_name, "version": p.version, "has_file": bool(p.file_stored),
                    "text": p.description, "acknowledged_at": a.get("at") if current else None})
    return out


def summary(db: Session, c: Candidate) -> dict:
    rows = for_candidate(db, c)
    return {"total": len(rows), "acknowledged": sum(1 for r in rows if r["acknowledged_at"])}


def policy_for(db: Session, c: Candidate, policy_id: int) -> HRPolicy:
    p = next((x for x in _policies(db, c) if x.id == policy_id), None)
    if p is None:
        raise HTTPException(404, "Policy not found")
    return p


def acknowledge(db: Session, c: Candidate, policy_id: int, ip: str | None = None) -> dict:
    from app.services import preboarding
    p = policy_for(db, c, policy_id)
    pb = preboarding.get(db, c)
    data = dict(pb.data or {})
    acks = dict(data.get("policies") or {})
    if (acks.get(str(p.id)) or {}).get("version") != p.version:
        acks[str(p.id)] = {"version": p.version, "at": datetime.utcnow().isoformat(timespec="seconds"),
                           "ip": (ip or "")[:64] or None}
        data["policies"] = acks
        pb.data = data
        flag_modified(pb, "data")
        db.commit()
    return next(r for r in for_candidate(db, c) if r["id"] == p.id)


def at_hire(db: Session, c: Candidate, emp: Employee) -> int:
    """Day 1: each policy accepted at its current version becomes the employee's acknowledgement. No commit."""
    made, acks = 0, _acks(db, c)
    for p in _policies(db, c, even_off=True):            # accepted before HR switched the step off
        a = acks.get(str(p.id)) or {}
        if a.get("version") != p.version:
            continue
        if db.query(PolicyAck.id).filter(PolicyAck.policy_id == p.id, PolicyAck.version == p.version,
                                         PolicyAck.employee_id == emp.id).first():
            continue
        try:
            at = datetime.fromisoformat(a["at"])
        except (KeyError, TypeError, ValueError):
            at = datetime.utcnow()
        db.add(PolicyAck(policy_id=p.id, version=p.version, employee_id=emp.id, acknowledged_at=at,
                         ip=a.get("ip"), device="join link"))
        made += 1
    return made
