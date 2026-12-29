"""
Roadmap 26 B: the company's statutory dues and the challans that pay them.

  StatutoryDue      one company, kind (pf / esi / tds / pt / lwf), state (PT / LWF), year and month: the amount
                    due (from the final payslips), the due date, the status and the reminders already sent
  StatutoryChallan  a payment against a due: PF TRRN, ESI challan no., TDS CIN (BSR code + date + serial),
                    PT / LWF receipt; the amount, the date, the receipt file
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base

DUE_KINDS = ("pf", "esi", "tds", "pt", "lwf", "tds_ns", "s01")
DUE_LABELS = {"pf": "PF", "esi": "ESI", "tds": "TDS on salary", "pt": "Professional tax", "lwf": "Labour welfare fund",
              "tds_ns": "TDS on contractors / fees",
              "s01": "S01 (PAYE, NIS, NHT, Education Tax, HEART)"}        # §79: Jamaica, one a company and month


class StatutoryDue(Base):
    __tablename__ = "statutory_dues"
    __table_args__ = (UniqueConstraint("entity_id", "kind", "state", "year", "month", name="uq_statutory_due"),)

    id          = Column(Integer, primary_key=True, index=True)
    entity_id   = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=True, index=True)
    kind        = Column(String(6), nullable=False)
    state       = Column(String(40), nullable=False, default="")       # PT / LWF; "" for the others
    year        = Column(Integer, nullable=False)
    month       = Column(Integer, nullable=False)
    amount      = Column(Float, nullable=False, default=0.0)
    people      = Column(Integer, nullable=False, default=0)
    detail      = Column(JSON, nullable=True)                           # {"employee": .., "employer": ..}
    due_date    = Column(Date, nullable=False)
    status      = Column(String(10), nullable=False, default="due")    # due / part / paid / late / overdue
    short_after_paid = Column(Float, nullable=True)                    # the due grew after it was paid
    reminded    = Column(JSON, nullable=True)                           # ["before", "on_day", "overdue:2026-12-18"]
    computed_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    challans = relationship("StatutoryChallan", back_populates="due", cascade="all, delete-orphan",
                            order_by="StatutoryChallan.paid_on")


class StatutoryChallan(Base):
    __tablename__ = "statutory_challans"

    id          = Column(Integer, primary_key=True, index=True)
    due_id      = Column(Integer, ForeignKey("statutory_dues.id", ondelete="CASCADE"), nullable=False, index=True)
    reference   = Column(String(60), nullable=False)        # TRRN / challan no / receipt no / CIN as text
    bsr_code    = Column(String(7), nullable=True)          # TDS: CIN = BSR code + date + serial
    serial      = Column(String(5), nullable=True)
    amount      = Column(Float, nullable=False)
    paid_on     = Column(Date, nullable=False)
    file_name   = Column(String(200), nullable=True)
    file_path   = Column(String(400), nullable=True)
    note        = Column(String(300), nullable=True)
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)

    due = relationship("StatutoryDue", back_populates="challans")


CERT_STATUSES = ("uploaded", "published", "unpublished", "replaced")


class TdsCertificate(Base):
    """Roadmap 26 C: a person's salary TDS certificate for a tax year, as TRACES made it: Form 130 from tax year
    2026-27 (Income-tax Act 2025), Form 16 before. Uploaded (matched by the PAN in the file name, or by hand),
    checked, then published to the person. Uploading again keeps the earlier one as "replaced"."""
    __tablename__ = "tds_certificates"

    id           = Column(Integer, primary_key=True, index=True)
    employee_id  = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=True, index=True)
    payee_id     = Column(Integer, ForeignKey("payees.id", ondelete="CASCADE"), nullable=True, index=True)   # 28 H
    quarter      = Column(Integer, nullable=True)                          # 28 H: a payee's certificate is quarterly
    entity_id    = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True)
    tax_year     = Column(Integer, nullable=False, index=True)             # its first year: 2026 = 2026-27
    form         = Column(String(4), nullable=False)                       # 130 / 16
    file_name    = Column(String(200), nullable=False)
    file_path    = Column(String(400), nullable=False)
    sha256       = Column(String(64), nullable=False)
    pan_in_name  = Column(String(10), nullable=True)
    signed       = Column(Boolean, nullable=False, default=False)
    version      = Column(Integer, nullable=False, default=1)
    status       = Column(String(12), nullable=False, default="uploaded")
    uploaded_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    uploaded_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    published_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    published_at = Column(DateTime, nullable=True)
    unpublish_reason = Column(String(300), nullable=True)
    downloads    = Column(Integer, nullable=False, default=0)

    employee = relationship("Employee", foreign_keys=[employee_id])
