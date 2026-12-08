from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, Date, Float, ForeignKey, Index, Integer, String, Time, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base

# comp_off: taken from comp-off credits (worked a holiday / weekly off);
# short: hourly "short leave" from the monthly allowance, no day balance.
LEAVE_TYPES = ("sick", "casual", "earned", "comp_off", "short", "wfh")   # wfh: work from home (no balance)
DAY_LEAVE_TYPES = ("sick", "casual", "earned")      # the ones with a yearly day balance
# pending_hr: the manager approved; a long or unpaid leave also needs HR
LEAVE_STATUSES = ("pending", "pending_hr", "approved", "rejected", "cancelled")   # 37 A1: cancelled
HALF_DAYS = ("first", "second")   # a half-day leave: which half of the shift is taken off

LEAVE_DEFAULTS = {
    "sick":    6,
    "casual":  12,
    "earned":  15,
}


class LeaveBalance(Base):
    __tablename__ = "leave_balances"

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False, index=True)
    leave_type  = Column(String(20), nullable=False)
    year        = Column(Integer, nullable=False)
    # Days are decimal: a half-day leave uses 0.5
    total_days  = Column(Float, nullable=False)
    used_days   = Column(Float, default=0)
    lop_days    = Column(Float, default=0)
    carried_days = Column(Float, nullable=False, default=0)   # brought from last year (in total_days)

    employee = relationship("Employee", back_populates="leave_balances")


class LeaveRequest(Base):
    __tablename__ = "leave_requests"
    __table_args__ = (Index("ix_leave_requests_employee_status", "employee_id", "status"),)   # load test (Stage 2)

    id            = Column(Integer, primary_key=True, index=True)
    employee_id   = Column(Integer, ForeignKey("employees.id"), nullable=False, index=True)
    leave_type    = Column(String(20), nullable=False)
    start_date    = Column(Date, nullable=False)
    end_date      = Column(Date, nullable=False)
    days_requested = Column(Float, nullable=False)          # 0.5 for a half day
    half_day      = Column(String(6), nullable=True)       # "first" / "second" (one day only); null = whole days
    is_lop        = Column(Boolean, default=False)
    lop_days      = Column(Float, default=0)
    status        = Column(String(20), default="pending", nullable=False)
    reason        = Column(String(500))
    approved_by   = Column(Integer, ForeignKey("employees.id"), nullable=True)
    # Phase 11 D: why it was rejected (optional; the employee sees it)
    decision_note = Column(String(500), nullable=True)
    # Short leave: the hours off on that day
    start_time    = Column(Time, nullable=True)
    end_time      = Column(Time, nullable=True)
    hours         = Column(Float, nullable=True)
    # Two-level approval: who approved first, when HR approves as well
    manager_approved_by = Column(Integer, ForeignKey("employees.id"), nullable=True)
    manager_approved_at = Column(DateTime, nullable=True)
    created_at    = Column(DateTime, default=datetime.utcnow)
    # 37 A1: what approval took ({"years": [{year, days, lop}], "comp_off": [{id, days}]}), given back on cancel
    ledger        = Column(JSON, nullable=True)
    cancelled_by  = Column(Integer, ForeignKey("employees.id"), nullable=True)
    cancelled_at  = Column(DateTime, nullable=True)
    cancel_note   = Column(String(500), nullable=True)

    employee = relationship("Employee", foreign_keys=[employee_id], back_populates="leave_requests")
    approver = relationship("Employee", foreign_keys=[approved_by])
    manager_approver = relationship("Employee", foreign_keys=[manager_approved_by])

    @property
    def employee_name(self) -> str | None:
        return self.employee.name if self.employee else None

    @property
    def employee_email(self) -> str | None:
        return self.employee.email if self.employee else None


COMP_OFF_STATUSES = ("pending", "approved", "rejected")


class CompOffCredit(Base):
    """Comp-off earned by working a holiday or a weekly off: claimed by the
    employee, approved by their manager (or HR). 0.5 day for at least a half
    day's work, 1 for a full day. Used FIFO by the earliest expiry; expires
    COMP_OFF_EXPIRY_DAYS after the day worked."""
    __tablename__ = "comp_off_credits"
    __table_args__ = (UniqueConstraint("employee_id", "worked_date", name="uq_comp_off_day"),)

    id            = Column(Integer, primary_key=True, index=True)
    employee_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    worked_date   = Column(Date, nullable=False)
    days          = Column(Float, nullable=False)              # 0.5 or 1
    reason        = Column(String(500), nullable=True)
    status        = Column(String(10), nullable=False, default="pending")
    decided_by    = Column(Integer, ForeignKey("employees.id"), nullable=True)
    decided_at    = Column(DateTime, nullable=True)
    decision_note = Column(String(500), nullable=True)
    expires_on    = Column(Date, nullable=False)
    used_days     = Column(Float, nullable=False, default=0)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])
    decider  = relationship("Employee", foreign_keys=[decided_by])
