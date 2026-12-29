import os
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import ensure_hr_area, ensure_self_or_admin, get_current_user, require_permission
from app.core.permissions import DOCUMENT_GENERATE, DOCUMENT_MANAGE
from app.models.document import DOCUMENT_STATUSES, EMPLOYEE_DOWNLOADABLE, Document
from app.models.employee import Employee
from app.models.leave import LeaveBalance
from app.models.payroll import PayrollRecord
from app.services import document_service, exit_extras, org_scope, signature_service
from app.services.audit_service import (
    AUTHZ_DENIED,
    DOCUMENT_DOWNLOADED,
    log_action,
    log_failure,
)
from app.services.notification_service import notify

router = APIRouter(prefix="/documents", tags=["Documents"])

# Types carrying compensation data.
CONFIDENTIAL_TYPES = ("payslip", "appraisal_letter", "promotion_letter")
# Stage 3: letters that carry pay (their templates print salary / stipend / payslip amounts): HR without
# pay access (an HR assistant) neither makes nor reads them for someone else
PAY_DOC_TYPES = frozenset({"payslip", "appraisal_letter", "promotion_letter", "salary_revision_letter",
                           "offer_letter", "appointment_letter", "internship_offer",
                           "employment_verification_letter",
                           "retirement_statement", "leaving_tax_statement",        # §77
                           "p45", "nis_contribution_letter", "p24_certificate",    # §79
                           "pension_exit_notice"})                                 # §80: the contributions
# §77: kept for HR to file (the notice to the labour office), never released to the person; §80: the pension
# administrator's notice and the fixed asset notice for Finance
HR_ONLY_TYPES = frozenset({"labour_office_notice", "pension_exit_notice", "fixed_asset_notice"})


def _is_pay_doc(db: Session, doc) -> bool:
    """A pay letter, or a Jamaican labour notice (§79: it carries the redundancy pay worked out)."""
    if doc.document_type in PAY_DOC_TYPES:
        return True
    if doc.document_type != "labour_office_notice" or not doc.employee_id:
        return False
    from app.services import jamaica_payroll, org_scope
    emp = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == doc.employee_id).first()
    return emp is not None and jamaica_payroll.is_jamaica(org_scope.entity_of(db, emp))

# Documents that go stale. A bank or landlord should not accept a verification
# letter issued a year ago. Days from issue; absent means it never expires.
DEFAULT_VALIDITY_DAYS = {
    "employment_verification_letter": 90,
}

DOCS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "stored_documents",
)
os.makedirs(DOCS_DIR, exist_ok=True)


def _letter_date(v):
    """A YYYY-MM-DD date in a sensible window (kept as text for the letter)."""
    from datetime import date
    if v is None or not str(v).strip():
        return None
    try:
        d = date.fromisoformat(str(v).strip())
    except ValueError:
        raise ValueError("A date (YYYY-MM-DD)")
    if not (date(1950, 1, 1) <= d <= date.today() + timedelta(days=730)):
        raise ValueError("A date between 1950 and 2 years from today")
    return d.isoformat()


class DocumentRequest(BaseModel):
    employee_id:      int
    document_type:    str
    month:            Optional[int]  = Field(None, ge=1, le=12)
    year:             Optional[int]  = Field(None, ge=2000, le=2100)
    message:          Optional[str]  = None
    subject:          Optional[str]  = None
    note:             Optional[str]  = None
    remarks:          Optional[str]  = None
    position:         Optional[str]  = None
    start_date:       Optional[str]  = None
    new_position:     Optional[str]  = None   # promotion_letter
    effective_date:   Optional[str]  = None   # promotion_letter, appraisal_letter
    revised_salary:   Optional[str]  = None   # appraisal_letter
    last_working_day: Optional[str]  = None   # relieving_letter


class DocumentRequestIn(DocumentRequest):
    """What HR sends from the screen (the app's own letters pass display text, e.g. "09 October 2026")."""

    @field_validator("start_date", "effective_date", "last_working_day")
    @classmethod
    def check_dates(cls, v):
        return _letter_date(v)

    @field_validator("revised_salary")
    @classmethod
    def check_revised(cls, v):
        import math
        from app.schemas.employee import MAX_MONTHLY_SALARY
        if v is None or not str(v).strip():
            return None
        try:
            n = float(str(v).replace(",", "").strip())
        except ValueError:
            raise ValueError("A monthly amount")
        if not math.isfinite(n) or not 0 < n <= MAX_MONTHLY_SALARY:
            raise ValueError(f"A monthly amount from 1 to {MAX_MONTHLY_SALARY:,}")
        return str(int(n)) if n.is_integer() else f"{n:.2f}"


class HTMLDocRequest(BaseModel):
    html: str = Field(..., max_length=1_000_000)   # a letter is ~10 KB: no multi-MB HTML into xhtml2pdf


@router.post("/generate")
def generate_document(
    payload: DocumentRequestIn,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(DOCUMENT_GENERATE)),
):
    # Generation is admin-only. The previous check allowed an employee to issue
    # documents for THEMSELVES — meaning anyone could mint their own offer,
    # experience or relieving letter on company letterhead. Employees may still
    # read and download documents issued to them (see /list and /download).
    employee = db.query(Employee).filter(Employee.id == payload.employee_id).first()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")
    if payload.document_type in exit_extras.LETTER_TYPES and exit_extras.latest_exit_hidden(
            db, current_user, employee.id):                 # §78 C
        raise HTTPException(status_code=403, detail="You can't make this letter for this person. Another HR person "
                                                    "has to make it.")
    if payload.document_type in PAY_DOC_TYPES:             # Stage 3: the pay area
        ensure_hr_area(current_user, "pay", db, request, subject_id=employee.id)

    # Required fields per document type. Without this the context builder below
    # silently falls back to "" (or the employee's designation), so an offer /
    # appraisal / relieving letter could be generated with a blank position,
    # joining date, salary, etc.
    REQUIRED_FIELDS = {
        "offer_letter":       [("position", "Position"), ("start_date", "Joining date")],
        "appointment_letter": [("position", "Position"), ("start_date", "Joining date")],
        "promotion_letter":   [("new_position", "New position"), ("effective_date", "Effective date")],
        "appraisal_letter":   [("revised_salary", "Revised salary"), ("effective_date", "Effective date")],
        "relieving_letter":   [("last_working_day", "Last working day")],
        "warning_letter":     [("message", "Message")],
    }
    missing = [
        label
        for field, label in REQUIRED_FIELDS.get(payload.document_type, [])
        if not str(getattr(payload, field) or "").strip()
    ]
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"{', '.join(missing)} required for a {payload.document_type.replace('_', ' ')}",
        )

    # Fetch reporting manager
    manager = (
        db.query(Employee).filter(Employee.id == employee.reporting_manager_id).first()
        if employee.reporting_manager_id else None
    )

    # Fetch leave balances for current year
    current_year = datetime.utcnow().year
    bal_rows = (
        db.query(LeaveBalance)
        .filter(LeaveBalance.employee_id == employee.id, LeaveBalance.year == current_year)
        .all()
    )
    leave_balance = {}
    for b in bal_rows:
        leave_balance[b.leave_type] = {
            "total":     b.total_days,
            "used":      b.used_days,
            "remaining": b.total_days - b.used_days,
        }
    # Fill defaults for any missing leave types (38 A: every yearly type of theirs)
    from app.services import leave_types
    for t in leave_types.available(db, employee):
        if t.yearly and t.code not in leave_balance:
            leave_balance[t.code] = {"total": t.days or 0, "used": 0, "remaining": t.days or 0}

    # Phase 6 A: the employee's entity decides the currency (and the company name on letters)
    from app.services import org_scope
    entity = org_scope.entity_of(db, employee)
    currency = (entity.currency if entity else "INR").upper()
    context_company = org_scope.letterhead(entity)
    context: dict = {
        "currency": currency,
        "currency_label": "Rs." if currency == "INR" else currency,
        "company": context_company,
        "employee": {
            "id":             employee.id,
            "code":           employee.employee_code,
            "name":           employee.name,
            "email":          employee.email,
            "department":     employee.department,
            "designation":    employee.designation,
            "monthly_salary": employee.monthly_salary,
            "join_date":      employee.join_date.strftime("%d %B %Y") if employee.join_date else "",
            "phone":          employee.phone or "",
            "employment_type": (employee.employment_type or "full_time").replace("_", " ").title(),
        },
        "manager_name":        manager.name if manager else "HR Manager",
        "manager_designation": manager.designation if manager else "HR Department",
        # pay letters are signed by the HR person who issues them (a line manager can't see pay)
        "signer_name":         current_user.name if payload.document_type in PAY_DOC_TYPES else None,
        "signer_designation":  ((current_user.designation or "Human Resources")
                                if payload.document_type in PAY_DOC_TYPES else None),
        "leave_balance":       leave_balance,
        "today":               datetime.utcnow().strftime("%d %B %Y"),
        "ref_no":              (f"{org_scope.initials(context_company)}/{payload.document_type[:3].upper()}/"
                                f"{datetime.utcnow().strftime('%Y')}/{employee.employee_code or f'{employee.id:04d}'}"),
        "message":             payload.message          or "",
        "subject":             payload.subject          or "",
        "note":                payload.note             or "",
        "remarks":             payload.remarks          or "",
        "position":            payload.position         or employee.designation or "",
        "start_date":          payload.start_date       or "",
        "new_position":        payload.new_position     or "",
        "effective_date":      payload.effective_date   or "",
        "revised_salary":      payload.revised_salary   or str(int(employee.monthly_salary)),
        "pay_stated":          bool(payload.revised_salary),      # the letter carries the new pay
        "last_working_day":    payload.last_working_day or "",
    }
    from app.services import salary_structure          # 26 D: letters show the structure, else Basic + 40 % HRA
    got = salary_structure.breakup_of(db, employee) if (employee.pay_basis or "monthly") == "monthly" else None
    if got is not None:
        br = got[0]
        context["salary_table"] = {
            "earnings": [x for x in br.lines if x["kind"] == "earning" and x["monthly"]],
            "employer": [x for x in br.lines if x["kind"] == "employer" and x["monthly"]],
            "gross": br.gross, "gross_annual": round(br.gross * 12, 2), "employer_total": br.employer_total,
            "ctc_monthly": br.ctc_monthly, "ctc_annual": br.ctc_annual, "structure": got[1].structure.name}
    elif (employee.pay_basis or "monthly") == "monthly":
        b = float(employee.monthly_salary or 0)
        context["today_rule"] = {"basic": b, "hra": round(b * 0.4, 2), "gross": round(b * 1.4, 2)}

    if payload.document_type == "payslip" and not (payload.month and payload.year):
        raise HTTPException(422, [{"loc": ["body", "month" if not payload.month else "year"], "type": "value_error",
                                   "msg": "Choose the month and year of the payslip"}])
    if payload.document_type == "payslip" and payload.month and payload.year:
        record = (
            db.query(PayrollRecord)
            .filter(
                PayrollRecord.employee_id == payload.employee_id,
                PayrollRecord.month       == payload.month,
                PayrollRecord.year        == payload.year,
                PayrollRecord.run_kind == "regular",
            )
            .first()
        )
        if not record:
            raise HTTPException(status_code=404, detail="Payroll record not found for given month/year")
        context["payroll"] = {
            "month":          record.month,
            "year":           record.year,
            "active_hours":   record.active_hours,
            "expected_hours": record.expected_hours,
            "basic_salary":   record.basic_salary,
            "hra":            getattr(record, "hra", 0.0),
            "overtime_pay":   getattr(record, "overtime_pay", 0.0),
            "bonus":          record.bonus,
            "deductions":     record.deductions,
            "tax":            record.tax,
            "employee_pf":    record.employee_pf,
            "employer_pf":    record.employer_pf,
            "esi":            record.esi,
            "tds":            record.tds,
            "leave_deduction": getattr(record, "leave_deduction", 0.0),
            "lop_days":       getattr(record, "lop_days", 0),
            "paid_days":      getattr(record, "paid_days", None),       # None: computed before pay by day
            "days_in_month":  getattr(record, "days_in_month", None),
            "late_days":      getattr(record, "late_days", None),
            "late_deduction": getattr(record, "late_deduction", None),
            "late_allowed":   settings.LATE_ALLOWED_PER_MONTH,
            "pay_basis":      getattr(record, "pay_basis", None),
            "pay_rate":       getattr(record, "pay_rate", None),
            "is_contractor":  bool(getattr(record, "is_contractor", False)),
            "agency":         employee.agency.name if getattr(employee, "agency", None) else None,
            "gross_salary":   record.gross_salary,
            "net_salary":     record.net_salary,
        }

    try:
        html_content = document_service.render_html(payload.document_type, context)
        pdf_bytes    = document_service.html_to_pdf(html_content)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # ── Versioning ───────────────────────────────────────────────────────────
    # The next version number comes from the highest version EVER issued for
    # this employee/type, including revoked ones. Skipping revoked rows would
    # let a version number repeat, and a version number that identifies two
    # different documents is worse than useless in an audit.
    siblings = (
        db.query(Document)
        .filter(
            Document.employee_id == payload.employee_id,
            Document.document_type == payload.document_type,
        )
        .order_by(Document.version.desc())
        .all()
    )
    next_version = (siblings[0].version + 1) if siblings else 1
    previous = next((d for d in siblings if d.status != "revoked"), None)

    # Archive EVERY live predecessor, not just the most recent one. Missing the
    # older ones would leave a superseded letter still downloadable.
    for old in siblings:
        if old.status in ("draft", "published"):
            old.status = "archived"

    # The version is part of the filename: a timestamp alone collides when two
    # documents are generated in the same second, and the second write would
    # silently overwrite the first file while both rows still referenced it.
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    filename  = f"{payload.document_type}_{employee.id}_v{next_version}_{timestamp}.pdf"
    file_path = os.path.join(DOCS_DIR, filename)

    from app.services import filestore            # 28 O: encrypted at rest
    filestore.write(file_path, pdf_bytes, scan=False)

    validity = DEFAULT_VALIDITY_DAYS.get(payload.document_type)
    doc = Document(
        employee_id   = payload.employee_id,
        document_type = payload.document_type,
        filename      = filename,
        file_path     = file_path,
        created_by    = current_user.id,
        html_content  = html_content,
        status        = "draft",     # released to the employee only on publish
        version       = next_version,
        supersedes    = previous.id if previous else None,
        is_confidential = payload.document_type in CONFIDENTIAL_TYPES,
        expires_at    = datetime.utcnow() + timedelta(days=validity) if validity else None,
        # Recorded at generation so any later edit to the file is detectable.
        content_hash  = signature_service.content_hash(pdf_bytes),
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    log_action(db, "document_generated", current_user.id, {
        "document_type": payload.document_type,
        "employee_id":   payload.employee_id,
        "filename":      filename,
        "version":       doc.version,
        "supersedes":    doc.supersedes,
    }, request=request, resource_type="document", resource_id=doc.id)

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _shown(db: Session, user: Employee):
    """§78 C: for HR, every document but the letters of an exit restricted to other HR (their own stay)."""
    hidden = exit_extras.hidden_letters(db, user) if user.role == "admin" else []
    return Document.id.notin_([d.id for d in hidden if d.employee_id != user.id])


def _managed_document(document_id: int, user: Employee, db: Session) -> Document:
    """A document HR acts on by its id; 404 when it is not there for them."""
    doc = db.query(Document).filter(Document.id == document_id, _shown(db, user)).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    return doc


def _authorised_document(filename: str, current_user: Employee, db: Session, request: Request) -> Document:
    """Resolve a filename to a document the caller is allowed to read.

    Previously these routes checked nothing: any authenticated user could fetch
    any document by name, and filenames are predictable
    (`{type}_{employee_id}_{timestamp}.pdf`). Ownership is now decided by the
    document row, never by the caller's input.

    Employees additionally see only PUBLISHED documents — a draft or revoked
    letter is not theirs to read yet, or any more.
    """
    safe_name = os.path.basename(filename)
    doc = db.query(Document).filter(Document.filename == safe_name, _shown(db, current_user)).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    if doc.document_type == "discipline_letter" and doc.employee_id != current_user.id:
        # 43 B: only the case's handlers, officer and appeal authority read someone's disciplinary letter
        from app.services.discipline import can_read_letter
        if not can_read_letter(db, current_user, doc):
            raise HTTPException(status_code=404, detail="Document not found")
        return doc
    if current_user.role == "admin":
        # Stage 3: the HR scope by entity already hides other entities' documents (org_scope filters the
        # query above: 404); a sub-role without pay access doesn't read someone else's pay letters
        if _is_pay_doc(db, doc):
            ensure_hr_area(current_user, "pay", db, request, subject_id=doc.employee_id)
        return doc

    if doc.employee_id != current_user.id:
        # Log the attempt, then 404 rather than 403: confirming the document
        # exists would itself leak that a colleague has one.
        log_failure(
            db, AUTHZ_DENIED, current_user.id, request=request,
            resource_type="document", resource_id=doc.id,
            details={"reason": "document_ownership_violation",
                     "filename": safe_name, "owner_id": doc.employee_id},
        )
        raise HTTPException(status_code=404, detail="Document not found")

    if doc.status not in EMPLOYEE_DOWNLOADABLE:
        raise HTTPException(
            status_code=403,
            detail=f"This document is {doc.status} and not available for download",
        )
    if doc.is_expired:
        raise HTTPException(
            status_code=403,
            detail="This document has expired. Please request a new one from HR.",
        )
    return doc


@router.get("/html/{filename}")
def get_document_html(
    filename: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    doc = _authorised_document(filename, current_user, db, request)
    if not doc.html_content:
        raise HTTPException(status_code=404, detail="Editable content not available — regenerate this document first")
    return {"html": doc.html_content}


@router.post("/from-html")
def generate_from_html(
    payload: HTMLDocRequest,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(DOCUMENT_GENERATE)),
):
    # Same gate as /generate: this renders arbitrary HTML to a PDF, so leaving
    # it open would simply be a longer route to the same forgery.
    try:
        pdf_bytes = document_service.html_to_pdf(payload.html)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="document_edited.pdf"'},
    )


@router.get("/download/{filename}")
def download_document(
    filename: str,
    request: Request,
    inline: bool = False,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    doc = _authorised_document(filename, current_user, db, request)

    safe_name = os.path.basename(filename)
    file_path = os.path.join(DOCS_DIR, safe_name)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Document not found")
    from app.services import filestore
    pdf_bytes = filestore.read(file_path)                       # 28 O: decrypted

    doc.download_count += 1
    doc.last_downloaded_at = datetime.utcnow()
    db.commit()

    # Download logging was a gap: generation was audited, retrieval was not.
    # For an HR system the retrieval is the more interesting event.
    log_action(
        db, DOCUMENT_DOWNLOADED, current_user.id,
        {"filename": safe_name, "document_type": doc.document_type,
         "employee_id": doc.employee_id, "version": doc.version},
        request=request, resource_type="document", resource_id=doc.id,
    )

    disposition = "inline" if inline else "attachment"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'{disposition}; filename="{safe_name}"'},
    )


@router.get("/list/{employee_id}")
def list_documents(
    employee_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    is_admin = current_user.role == "admin"
    if not is_admin and current_user.id != employee_id:
        ensure_self_or_admin(employee_id, current_user, db, request, "document_list")

    q = db.query(Document).filter(Document.employee_id == employee_id, _shown(db, current_user))
    if not is_admin:
        # An employee must not learn that a draft or revoked letter exists.
        q = q.filter(Document.status.in_(EMPLOYEE_DOWNLOADABLE))
    if current_user.id != employee_id:
        q = q.filter(Document.document_type != "discipline_letter")       # 43 B: seen in the case only

    docs = q.order_by(Document.created_at.desc()).all()
    return [_serialise_document(d, is_admin) for d in docs]


def _serialise_document(d: Document, is_admin: bool) -> dict:
    base = {
        "id":             d.id,
        "employee_id":    d.employee_id,
        "document_type":  d.document_type,
        "filename":       d.filename,
        "status":         d.status,
        "version":        d.version,
        "is_confidential": d.is_confidential,
        "created_at":     d.created_at.isoformat() if d.created_at else None,
        "published_at":   d.published_at.isoformat() if d.published_at else None,
        "expires_at":     d.expires_at.isoformat() if d.expires_at else None,
        "is_expired":     d.is_expired,
        "is_signed":      d.signature is not None,
    }
    if is_admin:
        # Administrative metadata: who issued it, who has read it, why it was
        # withdrawn. Not an employee's business, including for their own file.
        base.update({
            "employee_name":  d.employee.name if d.employee else None,
            "employee_email": d.employee.email if d.employee else None,
            "created_by":     d.creator.name if d.creator else None,
            "published_by":   d.publisher.name if d.publisher else None,
            "download_count": d.download_count,
            "last_downloaded_at": d.last_downloaded_at.isoformat() if d.last_downloaded_at else None,
            "supersedes":     d.supersedes,
            "revoke_reason":  d.revoke_reason,
            "signed_by":      d.signer.name if d.signer else None,
            "signed_at":      d.signed_at.isoformat() if d.signed_at else None,
            "content_hash":   d.content_hash,
        })
    return base


# ── Admin: lifecycle ─────────────────────────────────────────────────────────

class RevokeRequest(BaseModel):
    reason: Optional[str] = Field(None, max_length=300)

    @field_validator("reason")
    @classmethod
    def needs_reason(cls, v):
        v = (v or "").strip()
        if len(v) < 3:
            raise ValueError("Say why it is withdrawn")
        return v


def _pay_doc_guard(doc, user: Employee, db: Session, request: Request) -> None:
    """Pay letters and payslips: only HR with pay access releases, withdraws or signs them."""
    if _is_pay_doc(db, doc):
        ensure_hr_area(user, "pay", db, request, subject_id=doc.employee_id)


@router.get("")
def list_all_documents(
    status: Optional[str] = None,
    employee_id: Optional[int] = None,
    document_type: Optional[str] = None,
    limit: int = Query(500, ge=1, le=2000),
    offset: int = Query(0, ge=0, le=10_000_000),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(DOCUMENT_MANAGE)),
):
    """Organisation-wide document register, for the admin document console (newest first, a page at a time)."""
    from sqlalchemy import func as sa_func
    from sqlalchemy.orm import joinedload
    shown = _shown(db, current_user)
    q = db.query(Document).filter(shown)
    if status:
        if status not in DOCUMENT_STATUSES:
            raise HTTPException(status_code=400, detail=f"status must be one of {', '.join(DOCUMENT_STATUSES)}")
        q = q.filter(Document.status == status)
    if employee_id is not None:
        q = q.filter(Document.employee_id == employee_id)
    if document_type:
        q = q.filter(Document.document_type == document_type)
    q = q.filter(Document.document_type != "discipline_letter")           # 43 B: seen in the case only

    total = q.count()
    now = datetime.utcnow()
    expired = q.filter(Document.expires_at.isnot(None), Document.expires_at <= now).count()
    signed = q.filter(Document.signature.isnot(None), Document.signature != "").count()
    downloads = q.with_entities(sa_func.coalesce(sa_func.sum(Document.download_count), 0)).scalar() or 0
    docs = (q.options(joinedload(Document.employee), joinedload(Document.creator), joinedload(Document.publisher),
                      joinedload(Document.signer))
            .order_by(Document.created_at.desc(), Document.id.desc()).offset(offset).limit(limit).all())
    counts = dict(db.query(Document.status, sa_func.count(Document.id)).filter(shown).group_by(Document.status).all())
    return {
        "counts": {s: counts.get(s, 0) for s in DOCUMENT_STATUSES},
        "expired": expired,
        "signed": signed,
        "total_downloads": int(downloads),
        "total": total, "limit": limit, "offset": offset, "has_more": offset + len(docs) < total,
        "documents": [_serialise_document(d, True) for d in docs],
    }


@router.post("/{document_id}/publish")
def publish_document(
    document_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(DOCUMENT_MANAGE)),
):
    """Release a document to the employee. Until this happens they cannot see it."""
    doc = _managed_document(document_id, current_user, db)
    if doc.status == "revoked":
        raise HTTPException(status_code=400, detail="A revoked document cannot be republished — generate a new one")
    if doc.status != "draft":                               # archived = a newer version replaced it
        raise HTTPException(status_code=409, detail=f"This document is already {doc.status}: only a draft is published")
    if doc.document_type in HR_ONLY_TYPES:
        raise HTTPException(status_code=409, detail="HR files or sends this notice (the labour office, the pension "
                                                    "administrator, Finance): it is not published")
    _pay_doc_guard(doc, current_user, db, request)

    doc.status = "published"
    doc.published_at = datetime.utcnow()
    doc.published_by = current_user.id
    db.commit()
    db.refresh(doc)

    notify(
        db, doc.employee_id,
        title="New document available",
        message=f"Your {doc.document_type.replace('_', ' ')} is ready to download.",
        category="document", link="/documents", created_by=current_user.id,
    )
    log_action(
        db, "document_published", current_user.id,
        {"document_id": doc.id, "employee_id": doc.employee_id, "type": doc.document_type},
        request=request, resource_type="document", resource_id=doc.id,
    )
    return _serialise_document(doc, True)


@router.post("/{document_id}/revoke")
def revoke_document(
    document_id: int,
    payload: RevokeRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(DOCUMENT_MANAGE)),
):
    """Withdraw a document (issued in error, offer retracted).

    The row and file are kept deliberately: destroying the record of a document
    that was genuinely issued would defeat the audit trail. It simply stops
    being downloadable.
    """
    doc = _managed_document(document_id, current_user, db)
    if doc.status == "revoked":
        raise HTTPException(status_code=409, detail="This document is already withdrawn")
    _pay_doc_guard(doc, current_user, db, request)

    doc.status = "revoked"
    doc.revoked_at = datetime.utcnow()
    doc.revoked_by = current_user.id
    doc.revoke_reason = payload.reason
    db.commit()
    db.refresh(doc)

    log_action(
        db, "document_revoked", current_user.id,
        {"document_id": doc.id, "employee_id": doc.employee_id,
         "type": doc.document_type, "reason": payload.reason},
        request=request, resource_type="document", resource_id=doc.id,
    )
    return _serialise_document(doc, True)


@router.post("/{document_id}/archive")
def archive_document(
    document_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(DOCUMENT_MANAGE)),
):
    doc = _managed_document(document_id, current_user, db)

    doc.status = "archived"
    db.commit()
    db.refresh(doc)
    log_action(
        db, "document_archived", current_user.id,
        {"document_id": doc.id, "employee_id": doc.employee_id},
        request=request, resource_type="document", resource_id=doc.id,
    )
    return _serialise_document(doc, True)


@router.post("/{document_id}/sign")
def sign_document(
    document_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(DOCUMENT_MANAGE)),
):
    """Apply the issuing authority's signature to a document.

    Tamper-evidence, not a PKI signature — see signature_service for the exact
    guarantee. Signing a revoked document is refused: it would assert the
    document is current when it has been withdrawn.
    """
    doc = _managed_document(document_id, current_user, db)
    if doc.status == "revoked":
        raise HTTPException(status_code=400, detail="A revoked document cannot be signed")
    _pay_doc_guard(doc, current_user, db, request)
    if not doc.content_hash:
        raise HTTPException(
            status_code=400,
            detail="This document predates integrity hashing — regenerate it before signing",
        )

    doc.signed_at = datetime.utcnow()
    doc.signed_by = current_user.id
    doc.signature = signature_service.sign(doc.content_hash, current_user.id, doc.signed_at)
    db.commit()
    db.refresh(doc)

    log_action(
        db, "document_signed", current_user.id,
        {"document_id": doc.id, "employee_id": doc.employee_id, "type": doc.document_type},
        request=request, resource_type="document", resource_id=doc.id,
    )
    return _serialise_document(doc, True)


@router.get("/{document_id}/verify")
def verify_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(DOCUMENT_MANAGE)),
):
    """Re-hash the stored file and check it against what was recorded.

    Detects a PDF edited on disk after issue — the case a database record alone
    cannot catch.
    """
    doc = _managed_document(document_id, current_user, db)

    report = signature_service.verify(doc)
    return {
        "document_id": doc.id,
        "filename": doc.filename,
        "signed_by": doc.signer.name if doc.signer else None,
        "signed_at": doc.signed_at.isoformat() if doc.signed_at else None,
        **report,
    }


@router.get("/{document_id}/versions")
def document_versions(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(DOCUMENT_MANAGE)),
):
    """Full version chain for a document, newest first."""
    doc = _managed_document(document_id, current_user, db)

    chain = (
        db.query(Document)
        .filter(
            Document.employee_id == doc.employee_id,
            Document.document_type == doc.document_type,
            _shown(db, current_user),
        )
        .order_by(Document.version.desc())
        .all()
    )
    return {"versions": [_serialise_document(d, True) for d in chain]}
