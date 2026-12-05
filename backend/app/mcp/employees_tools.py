from fastmcp import Context

from app.mcp.server import mcp
from app.mcp.policy import annotations_for
from app.mcp.hr_client import client
from app.mcp.helpers import _get_access_token, _ok, _error

_EMPLOYEE_HINT = "Invalid employee id. Use list_employees() to get valid ids."


@mcp.tool(annotations=annotations_for("list_employees"))
async def list_employees(ctx: Context, search: str | None = None, include_inactive: bool = False):
    """Find employees by name, email or code, or list them (id, name, email, department, designation, role).
    Use it to get a person's id from their name. Admin only.

    Args:
        search: part of the name, email or employee code; leave out to list everyone.
        include_inactive: also deactivated employees (default: active only).
    """
    try:
        data = await client.list_employees(_get_access_token(ctx), include_inactive)
        rows = data.get("items", data) if isinstance(data, dict) else data
        total = len(rows)
        if search and search.strip():
            words = search.strip().lower().split()
            rows = [e for e in rows if all(w in " ".join(str(e.get(k) or "") for k in
                                                         ("name", "email", "employee_code")).lower() for w in words)]
        slim = [{k: e.get(k) for k in ("id", "name", "email", "department", "designation", "role", "employee_code",
                                       "is_active")} for e in rows]
        shown = slim[:50]
        msg = f"{len(slim)} of {total} employee(s)" + ("" if len(slim) <= 50 else "; the first 50 shown, search to narrow")
        return _ok(shown, message=msg)
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_employee"))
async def get_employee(employee_id: int, ctx: Context):
    """Get one employee's full record (name, email, department, designation,
    salary, role, status). Non-admins can only fetch their own record.

    Args:
        employee_id: the id from list_employees(search=name); never guess it.
    """
    try:
        data = await client.get_employee(_get_access_token(ctx), employee_id)
        return _ok(data)
    except Exception as exc:
        return _error(exc, hint_on_404=_EMPLOYEE_HINT)


@mcp.tool(annotations=annotations_for("create_employee"))
async def create_employee(
    name: str,
    email: str,
    ctx: Context,
    password: str = "employee123",
    department: str | None = None,
    designation: str | None = None,
    monthly_salary: float = 0.0,
    role: str = "employee",
    phone: str | None = None,
    employment_type: str = "full_time",
    reporting_manager_id: int | None = None,
):
    """Create a new employee. Admin only.

    Args:
        name: Full name.
        email: Work email (must be unique).
        password: Initial login password. Default 'employee123'.
        department: Department name.
        designation: Job title.
        monthly_salary: Monthly gross salary in rupees.
        role: 'employee' or 'admin'. Default 'employee'.
        phone: Optional phone number.
        employment_type: full_time | part_time | contract | intern.
        reporting_manager_id: Optional id of the reporting manager.
    """
    payload = {
        "name": name,
        "email": email,
        "password": password,
        "department": department,
        "designation": designation,
        "monthly_salary": monthly_salary,
        "role": role,
        "phone": phone,
        "employment_type": employment_type,
        "reporting_manager_id": reporting_manager_id,
    }
    try:
        data = await client.create_employee(_get_access_token(ctx), payload)
        return _ok(data, message=f"Employee '{name}' created", status_code=201)
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("update_employee"))
async def update_employee(
    employee_id: int,
    ctx: Context,
    name: str | None = None,
    department: str | None = None,
    designation: str | None = None,
    monthly_salary: float | None = None,
    role: str | None = None,
    is_active: bool | None = None,
    phone: str | None = None,
    employment_type: str | None = None,
    reporting_manager_id: int | None = None,
):
    """Update an employee. Admin only. Only the fields you pass are changed
    (email cannot be changed). Set is_active=false to deactivate.

    Args:
        employee_id: The employee's numeric id.
    """
    payload = {
        k: v for k, v in {
            "name": name,
            "department": department,
            "designation": designation,
            "monthly_salary": monthly_salary,
            "role": role,
            "is_active": is_active,
            "phone": phone,
            "employment_type": employment_type,
            "reporting_manager_id": reporting_manager_id,
        }.items() if v is not None
    }
    try:
        data = await client.update_employee(_get_access_token(ctx), employee_id, payload)
        return _ok(data, message="Employee updated")
    except Exception as exc:
        return _error(exc, hint_on_404=_EMPLOYEE_HINT)


@mcp.tool(annotations=annotations_for("delete_employee"))
async def delete_employee(employee_id: int, ctx: Context):
    """Delete an employee permanently. Admin only. You cannot delete your own
    account. Consider update_employee(is_active=false) to deactivate instead.

    Args:
        employee_id: The employee's numeric id.
    """
    try:
        await client.delete_employee(_get_access_token(ctx), employee_id)
        return _ok(None, message=f"Employee {employee_id} deleted")
    except Exception as exc:
        return _error(exc, hint_on_404=_EMPLOYEE_HINT)


@mcp.tool(annotations=annotations_for("list_employee_uploaded_documents"))
async def list_employee_uploaded_documents(employee_id: int, ctx: Context):
    """List files uploaded to an employee's record (ID proofs, certificates, etc.).

    For HR-issued letters (offer letters, payslips, etc.) use list_employee_documents.

    Args:
        employee_id: The employee's numeric id.
    """
    try:
        data = await client.list_employee_documents(_get_access_token(ctx), employee_id)
        return _ok(data)
    except Exception as exc:
        return _error(exc, hint_on_404=_EMPLOYEE_HINT)
