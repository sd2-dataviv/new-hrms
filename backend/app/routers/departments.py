"""Department and team management.

Reading the org structure is open to any authenticated user — knowing which
departments exist is not sensitive, and the UI needs it for filters. Changing
it requires DEPARTMENT_MANAGE (admin).
"""

from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_permission
from app.core.permissions import DEPARTMENT_MANAGE
from app.core.versioning import check_version, version_of
from app.models.department import Department, Team
from app.models.employee import Employee
from app.services import department_service
from app.services.audit_service import log_action

router = APIRouter(prefix="/departments", tags=["Departments"])


def _clean_name(v):
    from app.schemas.employee import check_plain
    if v is None:
        return v
    v = " ".join(str(v).split())
    if not v:
        raise ValueError("Give the department a name")
    return check_plain(v)


class DepartmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    code: str | None = Field(default=None, max_length=20)
    description: str | None = Field(default=None, max_length=500)
    head_id: int | None = None
    parent_id: int | None = None

    _name = field_validator("name")(_clean_name)


class DepartmentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    code: str | None = Field(default=None, max_length=20)
    description: str | None = Field(default=None, max_length=500)
    head_id: int | None = None
    parent_id: int | None = None
    is_active: bool | None = None

    _name = field_validator("name")(_clean_name)


def _clean_team(v):
    from app.schemas.employee import check_plain
    v = " ".join(str(v or "").split())
    if not v:
        raise ValueError("Give the team a name")
    return check_plain(v)


class TeamIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    department_id: int
    description: str | None = Field(default=None, max_length=500)
    lead_id: int | None = None

    _name = field_validator("name")(_clean_team)


def _field_error(field: str, msg: str, status_code: int = 422) -> HTTPException:
    return HTTPException(status_code, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _check_refs(db: Session, data: dict, dept_id: int | None = None) -> dict:
    """Code trimmed and unique, the parent an active department, the head an active person."""
    from app.schemas.employee import check_plain
    if "code" in data:
        code = (data["code"] or "").strip() or None
        try:
            check_plain(code)
        except ValueError as e:
            raise _field_error("code", str(e))
        if code and db.query(Department.id).filter(func.lower(Department.code) == code.lower(),
                                                   Department.id != (dept_id or -1)).first():
            raise _field_error("code", "Another department has this code", 409)
        data["code"] = code
    if "description" in data:
        data["description"] = (data["description"] or "").strip() or None
    if data.get("parent_id") is not None:
        parent = db.query(Department).filter(Department.id == data["parent_id"]).first()
        if parent is None:
            raise _field_error("parent_id", "Choose an existing department")
        if not parent.is_active:
            raise _field_error("parent_id", f"{parent.name} is switched off: choose an active department")
    if data.get("head_id") is not None:
        head = (db.query(Employee).filter(Employee.id == data["head_id"]).first()
                if 0 < data["head_id"] < 2**31 else None)
        if head is None or not head.is_active:
            raise _field_error("head_id", "Choose an active employee as the head")
    return data


class AssignIn(BaseModel):
    department_id: int | None = None
    team_id: int | None = None


def _headcount(db: Session, dept_id: int) -> int:
    return (
        db.query(Employee)
        .filter(Employee.department_id == dept_id, Employee.is_active == True)  # noqa: E712
        .count()
    )


def _headcounts(db: Session) -> dict[int, int]:
    """Active staff per department, in one query (lists)."""
    return dict(db.query(Employee.department_id, func.count(Employee.id))
                .filter(Employee.department_id.isnot(None), Employee.is_active == True)  # noqa: E712
                .group_by(Employee.department_id).all())


def _serialise(db: Session, d: Department, counts: dict[int, int] | None = None) -> dict:
    return {
        "id": d.id,
        "name": d.name,
        "code": d.code,
        "description": d.description,
        "parent_id": d.parent_id,
        "parent_name": d.parent.name if d.parent else None,
        "head_id": d.head_id,
        "head_name": d.head.name if d.head else None,
        "is_active": d.is_active,
        "version": version_of(d),
        "headcount": counts.get(d.id, 0) if counts is not None else _headcount(db, d.id),
        "teams": [
            {"id": t.id, "name": t.name, "lead_id": t.lead_id,
             "lead_name": t.lead.name if t.lead else None}
            for t in d.teams if t.is_active
        ],
    }


# ── Read ─────────────────────────────────────────────────────────────────────

@router.get("")
def list_departments(
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    q = db.query(Department).options(joinedload(Department.teams), joinedload(Department.head))
    if not include_inactive:
        q = q.filter(Department.is_active == True)  # noqa: E712
    departments = q.order_by(Department.name).all()
    counts = _headcounts(db)
    return {
        "total": len(departments),
        "departments": [_serialise(db, d, counts) for d in departments],
    }


@router.get("/tree")
def department_tree(
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    """Nested org chart. Built in Python from a single flat read — a recursive
    query would be more elegant but these trees are tiny."""
    departments = db.query(Department).filter(Department.is_active == True).all()  # noqa: E712
    counts = _headcounts(db)
    nodes = {d.id: {**_serialise(db, d, counts), "children": []} for d in departments}

    roots = []
    for d in departments:
        if d.parent_id and d.parent_id in nodes:
            nodes[d.parent_id]["children"].append(nodes[d.id])
        else:
            roots.append(nodes[d.id])
    return {"tree": roots}


@router.get("/{department_id}/members")
def department_members(
    department_id: int,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(DEPARTMENT_MANAGE)),
):
    """Roster for one department. Admin-only — a full member list with
    designations is more than the org chart needs to expose."""
    dept = db.query(Department).filter(Department.id == department_id).first()
    if not dept:
        raise HTTPException(status_code=404, detail="Department not found")

    members = (
        db.query(Employee)
        .filter(Employee.department_id == department_id)
        .order_by(Employee.name)
        .all()
    )
    return {
        "department": {"id": dept.id, "name": dept.name},
        "members": [
            {"id": e.id, "name": e.name, "email": e.email, "designation": e.designation,
             "role": e.role, "team_id": e.team_id, "is_active": e.is_active}
            for e in members
        ],
    }


# ── Write ────────────────────────────────────────────────────────────────────

@router.post("", status_code=status.HTTP_201_CREATED)
def create_department(
    payload: DepartmentIn,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(DEPARTMENT_MANAGE)),
):
    data = _check_refs(db, payload.model_dump())

    # the employee form matches a department in any case, so names are unique in any case
    existing = db.query(Department).filter(func.lower(Department.name) == payload.name.lower()).first()
    if existing and existing.is_active:
        raise HTTPException(status_code=400, detail="A department with that name already exists")

    if existing:
        # Reviving a previously deactivated department rather than refusing.
        # Names are unique, so the alternative is a permanent dead name that
        # can never be used again — and reusing THIS row keeps the historical
        # references (documents, analytics) pointing at the right department
        # instead of splitting its history across two ids.
        existing.is_active = True
        for field in payload.model_dump(exclude_unset=True):
            if data.get(field) is not None:
                setattr(existing, field, data[field])
        db.commit()
        db.refresh(existing)
        log_action(db, "department_reactivated", current_user.id,
                   {"department_id": existing.id, "name": existing.name},
                   request=request, resource_type="department", resource_id=existing.id)
        return _serialise(db, existing)

    dept = Department(**data)
    db.add(dept)
    db.commit()
    db.refresh(dept)

    log_action(db, "department_created", current_user.id,
               {"department_id": dept.id, "name": dept.name},
               request=request, resource_type="department", resource_id=dept.id)
    return _serialise(db, dept)


@router.put("/{department_id}")
def update_department(
    department_id: int,
    payload: DepartmentUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(DEPARTMENT_MANAGE)),
    if_match: Optional[str] = Header(None, alias="If-Match"),
):
    dept = db.query(Department).filter(Department.id == department_id).first()
    if not dept:
        raise HTTPException(status_code=404, detail="Department not found")
    check_version(dept, if_match, f"The {dept.name} department")

    if payload.parent_id is not None:
        if payload.parent_id == department_id:
            raise HTTPException(status_code=400, detail="A department cannot be its own parent")
        # Walk up from the proposed parent: if we meet ourselves, this edit
        # would create a cycle and every tree render would hang.
        seen, cursor = set(), payload.parent_id
        while cursor:
            if cursor == department_id:
                raise HTTPException(status_code=400, detail="That change would create a cycle in the hierarchy")
            if cursor in seen:
                break
            seen.add(cursor)
            parent = db.query(Department).filter(Department.id == cursor).first()
            cursor = parent.parent_id if parent else None

    if payload.name is not None and payload.name != dept.name:
        if db.query(Department).filter(func.lower(Department.name) == payload.name.lower(),
                                       Department.id != department_id).first():
            raise HTTPException(status_code=400, detail="A department with that name already exists")
        # Renames must propagate to the cached copy on every employee row.
        department_service.rename_department(db, dept, payload.name)

    # sent as null: cleared (top level, no code, no head); is_active null: unchanged
    data = _check_refs(db, {k: v for k, v in payload.model_dump(exclude_unset=True).items()
                            if k in ("code", "description", "head_id", "parent_id")}, department_id)
    if payload.is_active is False and dept.is_active:
        n = _headcount(db, department_id)
        if n:
            raise HTTPException(status_code=400,
                                detail=f"{n} active employee(s) are still in this department — reassign them first")
    for field, value in data.items():
        setattr(dept, field, value)
    if payload.is_active is not None:
        dept.is_active = payload.is_active
    db.commit()
    db.refresh(dept)

    log_action(db, "department_updated", current_user.id,
               {"department_id": dept.id, "name": dept.name},
               request=request, resource_type="department", resource_id=dept.id)
    return _serialise(db, dept)


@router.delete("/{department_id}", status_code=status.HTTP_204_NO_CONTENT)
def deactivate_department(
    department_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(DEPARTMENT_MANAGE)),
):
    """Deactivate rather than delete.

    Employees, documents and historical analytics reference this row; removing
    it would orphan them and rewrite the past.
    """
    dept = db.query(Department).filter(Department.id == department_id).first()
    if not dept:
        raise HTTPException(status_code=404, detail="Department not found")

    headcount = _headcount(db, department_id)
    if headcount:
        raise HTTPException(
            status_code=400,
            detail=f"{headcount} active employee(s) are still in this department — reassign them first",
        )

    dept.is_active = False
    db.commit()
    log_action(db, "department_deactivated", current_user.id,
               {"department_id": department_id},
               request=request, resource_type="department", resource_id=department_id)
    return None


@router.post("/teams", status_code=status.HTTP_201_CREATED)
def create_team(
    payload: TeamIn,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(DEPARTMENT_MANAGE)),
):
    dept = db.query(Department).filter(Department.id == payload.department_id).first()
    if not dept:
        raise HTTPException(status_code=404, detail="Department not found")
    if not dept.is_active:
        raise _field_error("department_id", f"{dept.name} is switched off")
    if db.query(Team.id).filter(Team.department_id == dept.id, func.lower(Team.name) == payload.name.lower()).first():
        raise _field_error("name", f"{dept.name} already has a team called {payload.name}", 409)
    if payload.lead_id is not None:
        lead = db.query(Employee).filter(Employee.id == payload.lead_id).first() if 0 < payload.lead_id < 2**31 else None
        if lead is None or not lead.is_active:
            raise _field_error("lead_id", "Choose an active employee as the lead")

    team = Team(**{**payload.model_dump(), "description": (payload.description or "").strip() or None})
    db.add(team)
    db.commit()
    db.refresh(team)

    log_action(db, "team_created", current_user.id,
               {"team_id": team.id, "name": team.name, "department_id": team.department_id},
               request=request, resource_type="team", resource_id=team.id)
    return {"id": team.id, "name": team.name, "department_id": team.department_id,
            "lead_id": team.lead_id}


@router.post("/assign/{employee_id}")
def assign_employee(
    employee_id: int,
    payload: AssignIn,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(DEPARTMENT_MANAGE)),
):
    """Move an employee between departments/teams.

    Goes through department_service so the denormalised name stays true.
    """
    employee = db.query(Employee).filter(Employee.id == employee_id).first()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    try:
        department_service.assign(db, employee, payload.department_id, payload.team_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    log_action(db, "employee_department_changed", current_user.id,
               {"employee_id": employee.id, "department_id": employee.department_id,
                "team_id": employee.team_id},
               request=request, resource_type="employee", resource_id=employee.id)
    return {
        "employee_id": employee.id,
        "department_id": employee.department_id,
        "department": employee.department,
        "team_id": employee.team_id,
    }
