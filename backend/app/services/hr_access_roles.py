"""
Roadmap 28 K: custom HR roles. Full Group HR creates, edits and deletes them; who has one is set on the
employee (routers/employees.py). The areas and switches are in core/access_areas.py.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core import access_areas as aa
from app.core.permissions import HR_ROLE_LABELS
from app.models.employee import Employee
from app.models.hr_access_role import HRAccessRole
from app.services.audit_service import log_action


def _q(db: Session, model):
    return db.query(model).execution_options(skip_scope=True)


def catalogue() -> dict:
    return {
        "areas": [{"key": k, "label": lb, "covers": cv} for k, (lb, cv, _) in aa.AREAS.items()],
        "switches": [{"key": k, "label": lb} for k, lb in aa.SWITCHES.items()],
        "templates": [{"key": k, "label": HR_ROLE_LABELS[k], **t} for k, t in aa.TEMPLATES.items()],
    }


def _people(db: Session, rid: int) -> list[Employee]:
    return (_q(db, Employee).filter(Employee.hr_access_role_id == rid, Employee.role == "admin")
            .order_by(Employee.name).all())


def _counts(db: Session) -> dict[int, int]:
    rows = (_q(db, Employee).with_entities(Employee.hr_access_role_id, Employee.id)
            .filter(Employee.hr_access_role_id.isnot(None), Employee.role == "admin").all())
    out: dict[int, int] = {}
    for rid, _ in rows:
        out[rid] = out.get(rid, 0) + 1
    return out


def view(r: HRAccessRole, people: int | list | None = None) -> dict:
    out = {"id": r.id, "name": r.name, "description": r.description or "", "areas": r.areas or {},
           "switches": r.switches or {}, "created_at": r.created_at.isoformat() if r.created_at else None,
           "updated_at": r.updated_at.isoformat() if r.updated_at else None}
    if isinstance(people, list):
        out["people"] = [{"id": e.id, "name": e.name, "email": e.email, "active": bool(e.is_active)} for e in people]
        out["people_count"] = len(people)
    else:
        out["people_count"] = people or 0
    return out


def listing(db: Session) -> list[dict]:
    counts = _counts(db)
    return [view(r, counts.get(r.id, 0)) for r in _q(db, HRAccessRole).order_by(HRAccessRole.name)]


def get(db: Session, rid: int) -> HRAccessRole:
    r = _q(db, HRAccessRole).filter(HRAccessRole.id == rid).first()
    if r is None:
        raise HTTPException(404, "Role not found")
    return r


def detail(db: Session, rid: int) -> dict:
    r = get(db, rid)
    return view(r, _people(db, rid))


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "type": "value_error", "msg": msg}])


def _check(db: Session, data: dict, rid: int | None) -> tuple[str, str | None, dict, dict]:
    name = " ".join(str(data.get("name") or "").split())
    if not name:
        raise _err("name", "Give the role a name")
    if len(name) > 80:
        raise _err("name", "At most 80 characters")
    if name.lower() in {v.lower() for v in HR_ROLE_LABELS.values()}:
        raise _err("name", "That is the name of a built-in HR access; choose another")
    same = _q(db, HRAccessRole).filter(HRAccessRole.name.ilike(name))
    if rid is not None:
        same = same.filter(HRAccessRole.id != rid)
    if same.first() is not None:
        raise _err("name", "A role with this name already exists")
    desc = (str(data.get("description") or "").strip() or None)
    if desc and len(desc) > 300:
        raise _err("description", "At most 300 characters")
    areas, switches = aa.clean(data.get("areas"), data.get("switches"))
    if not areas:
        raise _err("areas", "Give the role at least one area")
    if switches.get("approve") and not any(areas.get(k) == "change" for k in ("payroll", "expenses", "compliance")):
        raise _err("switches", "Approve and pay needs Change on Payroll, Expenses or Compliance")
    return name, desc, areas, switches


def save(db: Session, user: Employee, data: dict, rid: int | None = None) -> dict:
    name, desc, areas, switches = _check(db, data, rid)
    now = datetime.utcnow()
    if rid is None:
        r = HRAccessRole(name=name, description=desc, areas=areas, switches=switches, created_by=user.id,
                         created_at=now)
        db.add(r)
        db.commit()
        db.refresh(r)
        log_action(db, "hr_access_role_created", user.id, {"after": view(r)}, resource_type="hr_access_role",
                   resource_id=r.id)
        return view(r, 0)
    r = get(db, rid)
    before = view(r)
    r.name, r.description, r.areas, r.switches = name, desc, areas, switches
    r.updated_by, r.updated_at = user.id, now
    db.commit()
    db.refresh(r)
    n = len(_people(db, r.id))
    log_action(db, "hr_access_role_changed", user.id, {"before": before, "after": view(r), "people": n},
               resource_type="hr_access_role", resource_id=r.id)
    return view(r, n)


def delete(db: Session, user: Employee, rid: int) -> None:
    r = get(db, rid)
    n = _q(db, Employee).filter(Employee.hr_access_role_id == rid).count()
    if n:
        raise HTTPException(409, f"{n} {'person has' if n == 1 else 'people have'} this role: give them "
                                 "another one first")
    before = view(r)
    db.delete(r)
    db.commit()
    log_action(db, "hr_access_role_deleted", user.id, {"before": before}, resource_type="hr_access_role",
               resource_id=rid)


def options(db: Session) -> list[dict]:
    """For the employee form: the built-in HR access and the custom roles, as hr_role values."""
    out = [{"value": k, "label": HR_ROLE_LABELS[k], "custom": False} for k in HR_ROLE_LABELS]
    out += [{"value": f"custom:{r.id}", "label": r.name, "custom": True}
            for r in _q(db, HRAccessRole).order_by(HRAccessRole.name)]
    return out


def label_of(user: Employee) -> str | None:
    """The HR access label of an HR user: a custom role's name or the built-in label."""
    from app.core.permissions import custom_role_of, hr_role_of
    r = hr_role_of(user)
    if r is None:
        return None
    if r == "custom":
        role = custom_role_of(user)
        return role.name if role is not None else "Custom role"
    return HR_ROLE_LABELS.get(r)
