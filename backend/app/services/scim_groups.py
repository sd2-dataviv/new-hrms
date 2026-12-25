"""
§66 phase 6: SCIM Groups (RFC 7643 / 7644, the subset Microsoft Entra ID and Okta use) and HR's mapping of a group
to an HR role.

  to_resource / list_groups / get_group / create_group / replace_group / patch_group / delete_group
                                   the /api/scim/v2/Groups endpoints; members are the Users' ids
  recompute(db, employee_ids)      after a membership or mapping change: each person's HR role and scope from their
                                   mapped group with the highest priority (the lowest number)
  save_role / drop_role            HR's mapping (full Group HR only); full HR from a group needs a scope

Rules (the owner, §66 phase 6, next to Stage 3's "HR accounts are managed in the HRMS"):
  - full Group HR (full HR with no scope) is never given through SCIM;
  - an HR account made in the HRMS (role_source "manual") is never changed by a group;
  - a group can take away only the HR role a group gave (role_source "scim"): back to manager or employee;
  - every change is audited (scim_role_changed) and HR is told; a company's HR-account limit still applies.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.employee import Employee
from app.models.hr_access_role import HRAccessRole
from app.models.integrations import ApiKey
from app.models.org import HRScope
from app.models.sso import ScimGroup, ScimGroupMember, ScimGroupRole
from app.services.audit_service import log_action
from app.services.scim import LIST, MAX_RESULTS, PATCH, ScimError, _iso, actor, tell_hr

GROUP = "urn:ietf:params:scim:schemas:core:2.0:Group"
ROLES = ("assistant", "payroll", "auditor", "full")


# ─────────────────────────────────────────────────────────────── the resource

def to_resource(db: Session, g: ScimGroup, base: str, members: bool = True) -> dict:
    out = {"schemas": [GROUP], "id": str(g.id), "displayName": g.display_name,
           "meta": {"resourceType": "Group", "created": _iso(g.created_at),
                    "lastModified": _iso(g.updated_at or g.created_at), "location": f"{base}/Groups/{g.id}"}}
    if g.external_id:
        out["externalId"] = g.external_id
    if members:
        rows = (db.query(Employee.id, Employee.name).join(ScimGroupMember, ScimGroupMember.employee_id == Employee.id)
                .filter(ScimGroupMember.group_id == g.id).order_by(Employee.id).all())
        out["members"] = [{"value": str(i), "display": n, "$ref": f"{base}/Users/{i}"} for i, n in rows]
    return out


def get_group(db: Session, group_id: str) -> ScimGroup:
    g = db.get(ScimGroup, int(group_id)) if str(group_id).isdigit() else None
    if g is None:
        raise ScimError(404, f"Group {group_id} not found")
    return g


def list_groups(db: Session, base: str, filter_: str | None, start_index: int | None, count: int | None,
                excluded: str | None = None) -> dict:
    from app.services.scim import FILTER
    q = db.query(ScimGroup)
    if filter_:
        m = FILTER.match(filter_)
        if not m:
            raise ScimError(400, 'Only filters like displayName eq "HR Payroll" are supported', "invalidFilter")
        attr, value = m.group(1).strip().lower(), m.group(2).replace('\\"', '"').replace("\\\\", "\\")
        if attr == "displayname":
            q = q.filter(ScimGroup.display_name == value)
        elif attr == "externalid":
            q = q.filter(ScimGroup.external_id == value)
        elif attr == "id":
            q = q.filter(ScimGroup.id == (int(value) if value.isdigit() else -1))
        else:
            raise ScimError(400, f"Filtering on {attr} is not supported", "invalidFilter")
    total = q.count()
    start = max(1, int(start_index or 1))
    n = MAX_RESULTS if count is None else max(0, min(int(count), MAX_RESULTS))
    rows = q.order_by(ScimGroup.id).offset(start - 1).limit(n).all() if n else []
    with_members = "members" not in (excluded or "").lower()
    return {"schemas": [LIST], "totalResults": total, "startIndex": start, "itemsPerPage": len(rows),
            "Resources": [to_resource(db, g, base, with_members) for g in rows]}


def _name(v) -> str:
    v = str(v or "").strip()
    if not v or len(v) > 200:
        raise ScimError(400, "displayName: 1 to 200 characters", "invalidValue")
    return v


def _member_ids(db: Session, values) -> set[int]:
    ids = set()
    for m in values or []:
        v = str((m or {}).get("value") if isinstance(m, dict) else m or "").strip()
        if not v.isdigit() or db.get(Employee, int(v)) is None:
            raise ScimError(400, f"Member {v or '?'} is not a user here", "invalidValue")
        ids.add(int(v))
    return ids


def _members(db: Session, g: ScimGroup) -> set[int]:
    return {i for (i,) in db.query(ScimGroupMember.employee_id).filter(ScimGroupMember.group_id == g.id)}


def _set_members(db: Session, g: ScimGroup, want: set[int]) -> set[int]:
    have = _members(db, g)
    for i in want - have:
        db.add(ScimGroupMember(group_id=g.id, employee_id=i))
    if have - want:
        (db.query(ScimGroupMember).filter(ScimGroupMember.group_id == g.id,
                                          ScimGroupMember.employee_id.in_(have - want))
         .delete(synchronize_session=False))
    return have ^ want


def _audit(db: Session, action: str, key: ApiKey, g: ScimGroup, details: dict, request) -> None:
    log_action(db, action, None, {**details, "group": g.display_name, "api_key": actor(key), "api_key_id": key.id,
                                  "via": "scim"}, request=request, resource_type="scim_group", resource_id=g.id)


def create_group(db: Session, key: ApiKey, body: dict, base: str, request) -> dict:
    name = _name(body.get("displayName"))
    if db.query(ScimGroup.id).filter(ScimGroup.display_name == name).first():
        raise ScimError(409, f"A group named {name} already exists", "uniqueness")
    g = ScimGroup(display_name=name, external_id=(str(body.get("externalId") or "").strip()[:255] or None),
                  api_key_id=key.id, created_at=datetime.utcnow())
    db.add(g)
    db.flush()
    moved = _set_members(db, g, _member_ids(db, body.get("members")))
    db.commit()
    _audit(db, "scim_group_changed", key, g, {"how": "create", "members": len(moved)}, request)
    recompute(db, moved, key, request)
    return to_resource(db, g, base)


def replace_group(db: Session, key: ApiKey, g: ScimGroup, body: dict, base: str, request) -> dict:
    name = _name(body.get("displayName") or g.display_name)
    if name != g.display_name and db.query(ScimGroup.id).filter(ScimGroup.display_name == name).first():
        raise ScimError(409, f"A group named {name} already exists", "uniqueness")
    g.display_name = name
    if "externalId" in body:
        g.external_id = str(body.get("externalId") or "").strip()[:255] or None
    moved = _set_members(db, g, _member_ids(db, body.get("members"))) if "members" in body else set()
    g.updated_at = datetime.utcnow()
    db.commit()
    _audit(db, "scim_group_changed", key, g, {"how": "replace", "members_changed": len(moved)}, request)
    recompute(db, moved, key, request)
    return to_resource(db, g, base)


def _path_member(path: str) -> str | None:
    """members[value eq "12"] -> "12"."""
    import re
    m = re.match(r'^members\[\s*value\s+eq\s+"?([^"\]]+)"?\s*\]$', path.strip(), re.IGNORECASE)
    return m.group(1) if m else None


def patch_group(db: Session, key: ApiKey, g: ScimGroup, body: dict, base: str, request) -> dict:
    if PATCH not in (body.get("schemas") or [PATCH]):
        raise ScimError(400, "A PatchOp message is expected", "invalidSyntax")
    members = _members(db, g)
    before = set(members)
    for op in body.get("Operations") or []:
        kind = str(op.get("op") or "").lower()
        path = str(op.get("path") or "").strip()
        value = op.get("value")
        if not path and kind in ("add", "replace") and isinstance(value, dict):
            if "displayName" in value:
                g.display_name = _name(value["displayName"])
            if "externalId" in value:
                g.external_id = str(value["externalId"] or "").strip()[:255] or None
            if "members" in value:
                members = (members | _member_ids(db, value["members"]) if kind == "add"
                           else _member_ids(db, value["members"]))
            continue
        low = path.lower()
        if low == "displayname" and kind in ("add", "replace"):
            g.display_name = _name(value)
        elif low == "externalid" and kind in ("add", "replace"):
            g.external_id = str(value or "").strip()[:255] or None
        elif low == "members" and kind == "add":
            members |= _member_ids(db, value if isinstance(value, list) else [value])
        elif low == "members" and kind == "replace":
            members = _member_ids(db, value if isinstance(value, list) else [value])
        elif low == "members" and kind == "remove":
            members = set() if value is None else members - _member_ids(db, value if isinstance(value, list) else [value])
        elif kind == "remove" and _path_member(path):
            v = _path_member(path)
            members.discard(int(v) if v.isdigit() else -1)
        else:
            raise ScimError(400, f"Unsupported operation: {kind} {path}", "invalidPath")
    clash = db.query(ScimGroup.id).filter(ScimGroup.display_name == g.display_name, ScimGroup.id != g.id).first()
    if clash:
        db.rollback()
        raise ScimError(409, f"A group named {g.display_name} already exists", "uniqueness")
    moved = _set_members(db, g, members) if members != before else set()
    g.updated_at = datetime.utcnow()
    db.commit()
    _audit(db, "scim_group_changed", key, g, {"how": "patch", "members_changed": len(moved)}, request)
    recompute(db, moved, key, request)
    return to_resource(db, g, base)


def delete_group(db: Session, key: ApiKey, g: ScimGroup, request) -> None:
    people = _members(db, g)
    name = g.display_name
    db.query(ScimGroupMember).filter(ScimGroupMember.group_id == g.id).delete(synchronize_session=False)
    db.query(ScimGroupRole).filter(ScimGroupRole.group_id == g.id).delete(synchronize_session=False)
    db.delete(g)
    db.commit()
    log_action(db, "scim_group_changed", None, {"how": "delete", "group": name, "members": len(people),
                                               "api_key": actor(key), "via": "scim"},
               request=request, resource_type="scim_group", resource_id=None)
    recompute(db, people, key, request)


# ─────────────────────────────────────────────────────────────── HR roles from groups

def _role_of(emp: Employee) -> dict:
    return {"role": emp.role, "hr_role": emp.hr_role, "hr_access_role_id": emp.hr_access_role_id,
            "source": emp.role_source}


def _scope_items(db: Session, emp_id: int) -> list[tuple]:
    return sorted((r.entity_id, r.division_id, r.department_id, r.location_id)
                  for r in db.query(HRScope).filter(HRScope.employee_id == emp_id))


def _pick(db: Session, emp_id: int, roles: dict) -> ScimGroupRole | None:
    groups = [gid for (gid,) in db.query(ScimGroupMember.group_id).filter(ScimGroupMember.employee_id == emp_id)]
    found = sorted((roles[g] for g in groups if g in roles), key=lambda r: (r.priority, r.id))
    return found[0] if found else None


def recompute(db: Session, employee_ids, key: ApiKey | None = None, request=None) -> dict:
    """Each person's HR role from their groups. Returns {employee id: "given" | "changed" | "removed" | "kept" |
    "refused"}."""
    from app.services import org_scope
    out = {}
    roles = {r.group_id: r for r in db.query(ScimGroupRole)}
    for emp in db.query(Employee).filter(Employee.id.in_(list(employee_ids) or [-1])).order_by(Employee.id).all():
        if emp.role == "admin" and (emp.role_source or "manual") != "scim":
            out[emp.id] = "kept"                         # HR made in the HRMS: never changed by a group
            continue
        target = _pick(db, emp.id, roles)
        before, scope_before = _role_of(emp), _scope_items(db, emp.id)
        if target is None:
            if emp.role != "admin":
                continue
            has_team = db.query(Employee.id).filter(Employee.reporting_manager_id == emp.id,
                                                    Employee.is_active == True).first()  # noqa: E712
            emp.role, emp.hr_role, emp.hr_access_role_id = ("manager" if has_team else "employee"), None, None
            emp.role_source = "manual"
            db.query(HRScope).filter(HRScope.employee_id == emp.id).delete(synchronize_session=False)
            result, items = "removed", []
        else:
            try:
                items = org_scope.clean_items(db, target.scopes or [])
            except Exception:  # noqa: BLE001  (a site or department removed since the mapping was saved)
                db.rollback()
                out[emp.id] = "refused"
                _told(db, emp, key, request, "refused", before, None, "the group's scope is no longer valid")
                continue
            emp.role, emp.role_source = "admin", "scim"
            emp.hr_role = None if target.hr_access_role_id else target.hr_role
            emp.hr_access_role_id = target.hr_access_role_id
            if sorted(items) != scope_before:
                db.query(HRScope).filter(HRScope.employee_id == emp.id).delete(synchronize_session=False)
                for ent, div, dep, loc in items:
                    db.add(HRScope(employee_id=emp.id, entity_id=ent, division_id=div, department_id=dep,
                                   location_id=loc))
            result = "given" if before["role"] != "admin" else "changed"
        if _role_of(emp) == before and sorted(items) == scope_before:
            db.rollback()
            out[emp.id] = "kept"
            continue
        try:
            db.commit()
        except AppError as e:                            # e.g. the company's HR-account limit
            db.rollback()
            out[emp.id] = "refused"
            _told(db, emp, key, request, "refused", before, None, str(e.detail)[:200])
            continue
        out[emp.id] = result
        _told(db, emp, key, request, result, before, target, None)
    return out


def _told(db: Session, emp: Employee, key, request, result: str, before: dict, target, why: str | None) -> None:
    group = db.get(ScimGroup, target.group_id).display_name if target is not None else None
    log_action(db, "scim_role_changed", None,
               {"employee": emp.email, "result": result, "from": before, "to": _role_of(emp), "group": group,
                "scopes": _scope_items(db, emp.id), "why": why, "api_key": actor(key) if key else None,
                "via": "scim"}, request=request, resource_type="employee", resource_id=emp.id)
    text = {"given": f"Your identity provider gave {emp.name} an HR role through the group {group}.",
            "changed": f"Your identity provider changed {emp.name}'s HR role (group {group}).",
            "removed": f"Your identity provider took away {emp.name}'s HR role (no mapped group left).",
            "refused": f"Your identity provider's groups would give {emp.name} an HR role, but it was refused: {why}."}
    tell_hr(db, f"HR role from groups: {emp.name}", text[result], f"/employees/{emp.id}")
    db.commit()


# ─────────────────────────────────────────────────────────────── HR's mapping

def role_view(db: Session, g: ScimGroup, r: ScimGroupRole | None, names: dict) -> dict:
    from app.services import org_scope

    class _Row:
        def __init__(self, d):
            self.entity_id, self.division_id = d.get("entity_id"), d.get("division_id")
            self.department_id, self.location_id = d.get("department_id"), d.get("location_id")
    custom = db.get(HRAccessRole, r.hr_access_role_id) if r is not None and r.hr_access_role_id else None
    return {"id": g.id, "display_name": g.display_name, "external_id": g.external_id,
            "members": db.query(ScimGroupMember.id).filter(ScimGroupMember.group_id == g.id).count(),
            "role": None if r is None else {
                "hr_role": r.hr_role, "hr_access_role_id": r.hr_access_role_id,
                "hr_access_role": custom.name if custom else None, "priority": r.priority,
                "scopes": [{**s, "label": org_scope.row_label(_Row(s), names)} for s in (r.scopes or [])]}}


def save_role(db: Session, hr: Employee, g: ScimGroup, data: dict, request=None) -> dict:
    from app.services import org_scope
    hr_role, custom_id = data.get("hr_role"), data.get("hr_access_role_id")
    if bool(hr_role) == bool(custom_id):
        raise AppError(422, "Choose a built-in HR role or a custom one", "scim_role_invalid")
    if hr_role and hr_role not in ROLES:
        raise AppError(422, f"One of {', '.join(ROLES)}", "scim_role_invalid")
    if custom_id and db.get(HRAccessRole, custom_id) is None:
        raise AppError(422, "That custom HR role does not exist", "scim_role_invalid")
    items = org_scope.clean_items(db, data.get("scopes") or [])
    if hr_role == "full" and not items:
        raise AppError(422, "Full HR from the identity provider needs a scope (a company, site or department): "
                            "full Group HR is given only in the HRMS", "scim_group_hr_refused")
    priority = int(data.get("priority") or 100)
    if not 1 <= priority <= 1000:
        raise AppError(422, "Priority: 1 to 1000 (the lowest wins)", "scim_role_invalid")
    r = db.query(ScimGroupRole).filter(ScimGroupRole.group_id == g.id).first() or ScimGroupRole(
        group_id=g.id, created_by=hr.id, created_at=datetime.utcnow())
    r.hr_role, r.hr_access_role_id, r.priority = hr_role or None, custom_id or None, priority
    r.scopes = [{"entity_id": e, "division_id": d, "department_id": p, "location_id": loc} for e, d, p, loc in items]
    r.updated_at = datetime.utcnow()
    db.add(r)
    db.commit()
    log_action(db, "scim_group_role_saved", hr.id, {"group": g.display_name, "hr_role": r.hr_role,
                                                    "hr_access_role_id": r.hr_access_role_id, "scopes": r.scopes,
                                                    "priority": r.priority},
               request=request, resource_type="scim_group", resource_id=g.id)
    return {"results": recompute(db, _members(db, g), None, request)}


def drop_role(db: Session, hr: Employee, g: ScimGroup, request=None) -> dict:
    db.query(ScimGroupRole).filter(ScimGroupRole.group_id == g.id).delete(synchronize_session=False)
    db.commit()
    log_action(db, "scim_group_role_removed", hr.id, {"group": g.display_name}, request=request,
               resource_type="scim_group", resource_id=g.id)
    return {"results": recompute(db, _members(db, g), None, request)}
