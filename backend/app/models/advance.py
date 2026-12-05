"""
Roadmap 28 I: a salary advance the worker asks for, out of the pay earned so far this month. Pay HR approves
it, it is paid in a payment batch (26 A), and once paid it becomes an EmployeeLoan (kind advance) recovered
in that month's payroll.
"""
from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base

STATUSES = ("requested", "approved", "rejected", "paid", "cancelled")


class SalaryAdvance(Base):
    __tablename__ = "salary_advances"

    id            = Column(Integer, primary_key=True, index=True)
    employee_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True)
    year          = Column(Integer, nullable=False)
    month         = Column(Integer, nullable=False)
    amount        = Column(Float, nullable=False)               # asked
    approved_amount = Column(Float, nullable=True)
    currency      = Column(String(3), nullable=False, default="INR")
    working       = Column(JSON, nullable=True)                 # the earned-so-far working and the limit when asked
    reason        = Column(String(300), nullable=True)
    status        = Column(String(10), nullable=False, default="requested")
    decided_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at    = Column(DateTime, nullable=True)
    reject_reason = Column(String(300), nullable=True)
    loan_id       = Column(Integer, ForeignKey("employee_loans.id", ondelete="SET NULL"), nullable=True)
    paid_at       = Column(DateTime, nullable=True)
    payment_ref   = Column(String(40), nullable=True)
    note          = Column(String(300), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])
