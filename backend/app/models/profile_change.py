"""
Phase 14 F: a person's request to change a sensitive detail, approved by HR.

  groups   name / phone / address / emergency / bank
  status   pending → approved / rejected; cancelled by the person
The old values are kept for the record (a bank account masked to its last 4 digits).
"""
from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Index, Integer, String, text
from sqlalchemy.orm import relationship

from app.core.database import Base

GROUPS = ("name", "phone", "address", "emergency", "bank")
STATUSES = ("pending", "approved", "rejected", "cancelled")


class ProfileChangeRequest(Base):
    __tablename__ = "profile_change_requests"
    __table_args__ = (Index("uq_profile_change_open", "employee_id", "group", unique=True,   # one waiting per group
                            postgresql_where=text("status = 'pending'"), sqlite_where=text("status = 'pending'")),)

    id            = Column(Integer, primary_key=True, index=True)
    employee_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    group         = Column(String(12), nullable=False)
    new_values    = Column(JSON, nullable=False)
    old_values    = Column(JSON, nullable=True)
    note          = Column(String(300), nullable=True)                # the person's reason
    proof_stored  = Column(String(120), nullable=True)
    proof_name    = Column(String(120), nullable=True)
    proof_type    = Column(String(40), nullable=True)
    status        = Column(String(10), nullable=False, default="pending", index=True)
    reject_reason = Column(String(300), nullable=True)
    decided_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at    = Column(DateTime, nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])
