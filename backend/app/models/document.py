from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base

# Lifecycle states.
#   draft     — generated, visible to admins only. Employees cannot see or download.
#   published — released to the employee; this is the only state they may download.
#   archived  — superseded or no longer current; admin-visible, not employee-downloadable.
#   revoked   — withdrawn (issued in error, retracted offer). Never downloadable by
#               the employee, and kept rather than deleted so the trail survives.
DOCUMENT_STATUSES = ("draft", "published", "archived", "revoked")

# The state an employee is allowed to download. One value, deliberately: any
# future state is non-downloadable until someone decides otherwise.
EMPLOYEE_DOWNLOADABLE = ("published",)


class Document(Base):
    __tablename__ = "documents"

    id            = Column(Integer, primary_key=True, index=True)
    employee_id   = Column(Integer, ForeignKey("employees.id"), nullable=False, index=True)
    document_type = Column(String(50), nullable=False, index=True)
    filename      = Column(String(255), nullable=False, index=True)
    file_path     = Column(String(500), nullable=False)
    created_by    = Column(Integer, ForeignKey("employees.id"), nullable=True)
    created_at    = Column(DateTime, default=datetime.utcnow)
    html_content  = Column(Text, nullable=True)

    # ── Lifecycle ────────────────────────────────────────────────────────────
    status        = Column(String(20), default="draft", nullable=False, index=True)
    published_at  = Column(DateTime, nullable=True)
    published_by  = Column(Integer, ForeignKey("employees.id"), nullable=True)
    revoked_at    = Column(DateTime, nullable=True)
    revoked_by    = Column(Integer, ForeignKey("employees.id"), nullable=True)
    revoke_reason = Column(String(500), nullable=True)

    # ── Versioning ───────────────────────────────────────────────────────────
    # Regenerating a document of the same type for the same employee supersedes
    # the previous one rather than overwriting it: the old file stays on disk
    # and in the table, archived, so an issued letter can always be produced
    # again exactly as the employee received it.
    version      = Column(Integer, default=1, nullable=False)
    supersedes   = Column(Integer, ForeignKey("documents.id"), nullable=True)

    # ── Access tracking ──────────────────────────────────────────────────────
    download_count     = Column(Integer, default=0, nullable=False)
    last_downloaded_at = Column(DateTime, nullable=True)

    # Payslips and salary letters carry compensation data. Flagged so a future
    # sharing/forwarding feature has something to refuse on.
    is_confidential = Column(Boolean, default=False, nullable=False)

    # ── Expiry ───────────────────────────────────────────────────────────────
    # Verification letters go stale: a bank or landlord should not accept one
    # issued a year ago. Null means the document does not expire.
    expires_at = Column(DateTime, nullable=True, index=True)

    # ── Integrity / signature ────────────────────────────────────────────────
    # SHA-256 of the PDF bytes as written. Re-hashing the file on disk and
    # comparing detects any later modification.
    content_hash = Column(String(64), nullable=True)
    # HMAC over (content_hash, signer, timestamp) using SECRET_KEY. This is
    # tamper-evidence, NOT a PKI digital signature — it proves the file has not
    # changed since this server signed it, but cannot be verified by an outside
    # party who lacks the key.
    signature   = Column(String(64), nullable=True)
    signed_at   = Column(DateTime, nullable=True)
    signed_by   = Column(Integer, ForeignKey("employees.id"), nullable=True)

    signer = relationship("Employee", foreign_keys=[signed_by])

    @property
    def is_expired(self) -> bool:
        return self.expires_at is not None and self.expires_at <= datetime.utcnow()

    employee  = relationship("Employee", foreign_keys=[employee_id])
    creator   = relationship("Employee", foreign_keys=[created_by])
    publisher = relationship("Employee", foreign_keys=[published_by])

    @property
    def is_employee_visible(self) -> bool:
        return self.status in EMPLOYEE_DOWNLOADABLE and not self.is_expired
