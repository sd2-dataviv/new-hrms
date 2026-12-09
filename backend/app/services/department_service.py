"""Department and team assignment.

Single write path for the `Employee.department` / `Employee.department_id`
pair. That column is a denormalised copy of the department name, kept so the
existing analytics group-bys and filters do not need a join; the price is that
it can drift if anyone writes it directly. Routing every change through here is
what stops that.
"""

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.department import Department, Team
from app.models.employee import Employee


def assign(
    db: Session,
    employee: Employee,
    department_id: int | None = None,
    team_id: int | None = None,
    commit: bool = True,
) -> Employee:
    """Move an employee to a department and/or team, keeping the cached name true.

    Passing department_id=None clears the assignment (and the cached name);
    omit the argument entirely to leave it untouched.
    """
    if department_id is not None:
        dept = db.query(Department).filter(Department.id == department_id).first()
        if dept is None:
            raise ValueError(f"Department {department_id} does not exist")
        employee.department_id = dept.id
        employee.department = dept.name          # the invariant

    if team_id is not None:
        team = db.query(Team).filter(Team.id == team_id).first()
        if team is None:
            raise ValueError(f"Team {team_id} does not exist")
        # A team belongs to a department; assigning one implies the other.
        # Allowing them to disagree would make "which department is this
        # employee in" unanswerable.
        if employee.department_id is not None and team.department_id != employee.department_id:
            raise ValueError("That team belongs to a different department")
        if employee.department_id is None:
            employee.department_id = team.department_id
            dept = db.query(Department).filter(Department.id == team.department_id).first()
            employee.department = dept.name if dept else None
        employee.team_id = team.id

    if commit:
        db.commit()
        db.refresh(employee)
    return employee


class UnknownDepartment(ValueError):
    """37 B3: the name is not in Organisation → Departments."""


def assign_by_name(db: Session, employee: Employee, name: str | None, commit: bool = True,
                   create: bool = True) -> Employee:
    """Put an employee in the department called `name`, creating it if needed.

    For forms that take a department name. Writing employee.department directly
    would leave department_id unset — the drift this module exists to prevent.
    An empty name clears the assignment.
    """
    name = (name or "").strip()
    if not name:
        employee.department_id = None
        employee.department = None
        employee.team_id = None
    else:
        dept = (db.query(Department).filter(Department.name == name).first()
                or db.query(Department).filter(func.lower(Department.name) == name.lower()).first())
        if dept is None and not create:
            raise UnknownDepartment(f"No department '{name}': add it under Organisation → Departments first")
        if dept is not None and not dept.is_active and not create:     # never switched back on in silence
            raise UnknownDepartment(f"{dept.name} is switched off: switch it on under Organisation → Departments first")
        if dept is None:
            dept = Department(name=name, is_active=True)
            db.add(dept)
            db.flush()
        dept.is_active = True
        if employee.department_id != dept.id:
            employee.team_id = None   # a team never outlives its department
        employee.department_id = dept.id
        employee.department = dept.name
    if commit:
        db.commit()
        db.refresh(employee)
    return employee


def rename_department(db: Session, dept: Department, new_name: str) -> None:
    """Rename a department and refresh every cached copy.

    Without this second step the employees table would keep the old name and
    every department-grouped analytic would report a department that no longer
    exists alongside the one that does.
    """
    dept.name = new_name
    db.query(Employee).filter(Employee.department_id == dept.id).update(
        {"department": new_name}, synchronize_session=False
    )
    db.commit()


def sync_cached_names(db: Session) -> int:
    """Repair drift between department_id and the cached name.

    Belt-and-braces for data written before this service existed, or by a
    direct SQL edit. Returns the number of rows corrected.
    """
    fixed = 0
    rows = (
        db.query(Employee, Department)
        .join(Department, Employee.department_id == Department.id)
        .filter(Employee.department != Department.name)
        .all()
    )
    for employee, dept in rows:
        employee.department = dept.name
        fixed += 1
    if fixed:
        db.commit()
    return fixed
