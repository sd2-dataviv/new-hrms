"""
Phase 5 (ONB-06): Payroll checks a new employee's pay, bank and IDs before payroll pays them.

  PayrollCheck   one per new record (hire, Add Employee, import, or caught at the payroll run): pending ->
                 approved, or returned with a reason and sent again; while it is open, the person's pay is held
"""
from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base

SOURCES = ("hire", "add", "import", "payroll")
STATUSES = ("pending", "returned", "approved")
OPEN = ("pending", "returned")


class PayrollCheck(Base):
    __tablename__ = "payroll_checks"

    id           = Column(Integer, primary_key=True, index=True)
    employee_id  = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    candidate_id = Column(Integer, ForeignKey("candidates.id", ondelete="SET NULL"), nullable=True)
    entity_id    = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True, index=True)
    source       = Column(String(10), nullable=False)
    status       = Column(String(10), nullable=False, default="pending", index=True)
    makers       = Column(JSON, nullable=False, default=list)       # who entered or checked the data: never the approver
    snapshot     = Column(JSON, nullable=True)                      # what was approved (hashes and last 4 only)
    note         = Column(String(500), nullable=True)               # the return reason, or the approval note
    decided_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at   = Column(DateTime, nullable=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at   = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])
