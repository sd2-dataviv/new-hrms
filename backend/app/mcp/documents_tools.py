from fastmcp import Context

from app.mcp.server import mcp
from app.mcp.policy import annotations_for
from app.mcp.hr_client import client
from app.mcp.helpers import _get_access_token, _ok, _error

_DOC_HINT = "Invalid document id. Use list_documents() to find one."
_DOC_TYPES = (
    "offer_letter | payslip | warning_letter | experience_letter | "
    "promotion_letter | appraisal_letter | relieving_letter | appointment_letter"
)


@mcp.tool(annotations=annotations_for("generate_document"))
async def generate_document(
    employee_id: int,
    document_type: str,
    ctx: Context,
    month: int | None = None,
    year: int | None = None,
    position: str | None = None,
    start_date: str | None = None,
    new_position: str | None = None,
    effective_date: str | None = None,
    revised_salary: str | None = None,
    last_working_day: str | None = None,
    message: str | None = None,
    note: str | None = None,
):
    """Generate a PDF document (letter/payslip) for an employee. Admin only.
    Required extra fields depend on document_type (e.g. offer_letter needs
    position + start_date; payslip needs month + year; appraisal_letter needs
    revised_salary + effective_date; relieving_letter needs last_working_day).

    Args:
        employee_id: The employee's numeric id.
        document_type: One of {offer_letter | payslip | warning_letter |
            experience_letter | promotion_letter | appraisal_letter |
            relieving_letter | appointment_letter}.
        month, year: For payslip.
        position, start_date: For offer/appointment letters.
        new_position, effective_date: For promotion letter.
        revised_salary, effective_date: For appraisal letter.
        last_working_day: For relieving letter.
        message: For warning letter.
        note: Optional note for experience/relieving letters.
    """
    payload = {k: v for k, v in {
        "employee_id": employee_id, "document_type": document_type,
        "month": month, "year": year, "position": position, "start_date": start_date,
        "new_position": new_position, "effective_date": effective_date,
        "revised_salary": revised_salary, "last_working_day": last_working_day,
        "message": message, "note": note,
    }.items() if v is not None}
    try:
        return _ok(await client.generate_document(_get_access_token(ctx), payload),
                   message=f"{document_type} generated", status_code=201)
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("list_documents"))
async def list_documents(
    ctx: Context,
    status: str | None = None,
    employee_id: int | None = None,
    document_type: str | None = None,
):
    """List generated documents, optionally filtered. Admin.

    Args:
        status: Document status filter (e.g. generated, published, revoked).
        employee_id: Filter to one employee.
        document_type: Filter by type.
    """
    params = {"status": status, "employee_id": employee_id, "document_type": document_type}
    try:
        return _ok(await client.list_documents(_get_access_token(ctx), params))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("list_employee_documents"))
async def list_employee_documents(employee_id: int, ctx: Context):
    """List documents issued to a specific employee. Self or admin.

    Args:
        employee_id: The employee's numeric id.
    """
    try:
        return _ok(await client.list_employee_docs(_get_access_token(ctx), employee_id))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("publish_document"))
async def publish_document(document_id: int, ctx: Context):
    """Publish a generated document (make it official). Admin.

    Args:
        document_id: The document's numeric id.
    """
    try:
        return _ok(await client.document_action(_get_access_token(ctx), document_id, "publish"),
                   message="Document published")
    except Exception as exc:
        return _error(exc, hint_on_404=_DOC_HINT)


@mcp.tool(annotations=annotations_for("revoke_document"))
async def revoke_document(document_id: int, ctx: Context):
    """Revoke a published document. Admin.

    Args:
        document_id: The document's numeric id.
    """
    try:
        return _ok(await client.document_action(_get_access_token(ctx), document_id, "revoke"),
                   message="Document revoked")
    except Exception as exc:
        return _error(exc, hint_on_404=_DOC_HINT)


@mcp.tool(annotations=annotations_for("verify_document"))
async def verify_document(document_id: int, ctx: Context):
    """Verify a document's authenticity / status.

    Args:
        document_id: The document's numeric id.
    """
    try:
        return _ok(await client.verify_document(_get_access_token(ctx), document_id))
    except Exception as exc:
        return _error(exc, hint_on_404=_DOC_HINT)


@mcp.tool(annotations=annotations_for("get_document_versions"))
async def get_document_versions(document_id: int, ctx: Context):
    """List the version history of a document.

    Args:
        document_id: The document's numeric id.
    """
    try:
        return _ok(await client.document_versions(_get_access_token(ctx), document_id))
    except Exception as exc:
        return _error(exc, hint_on_404=_DOC_HINT)
