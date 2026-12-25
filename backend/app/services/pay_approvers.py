"""
Phase 7 (§66): who may approve pay for a company. Shared by incentive runs, payroll finalising and the payroll
check of new hires (Phase 5 uses the same names).

  can_decide(user, approving)   a pay HR person; approving needs the approve switch on a custom role; never the auditor
  approvers(db, entity_id)      the active pay HR people covering that company who may approve
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.employee import Employee


def can_decide(user, approving: bool = True) -> bool:
    from app.core.permissions import area_level, has_switch, hr_area_allowed, hr_role_of
    if getattr(user, "role", None) != "admin" or not hr_area_allowed(user, "pay"):
        return False
    r = hr_role_of(user)
    if r == "auditor":
        return False
    if r == "custom":
        return area_level(user, "payroll") == "change" and (not approving or has_switch(user, "approve"))
    return True


def approvers(db: Session, entity_id: int | None) -> list[int]:
    """Group HR, and HR whose companies include this one (the default company when None)."""
    from app.models.org import HRScope
    from app.services import org_scope
    if entity_id is None:
        ent = org_scope.default_entity(db)
        entity_id = ent.id if ent is not None else None
    scopes: dict[int, list] = {}
    for r in db.query(HRScope).execution_options(skip_scope=True).all():
        scopes.setdefault(r.employee_id, []).append(r)
    out = []
    for h in (db.query(Employee).execution_options(skip_scope=True)
              .filter(Employee.role == "admin", Employee.is_active == True)):  # noqa: E712
        if not can_decide(h):
            continue
        mine = scopes.get(h.id)
        if mine is not None and not any(r.division_id is None and r.entity_id == entity_id for r in mine):
            continue
        out.append(h.id)
    return sorted(out)
