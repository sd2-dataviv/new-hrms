from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, Date, Float, ForeignKey, Index, Integer, String, Time, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base

# 38: the six built-in codes (the leave_types table holds them and HR's own; services/leave_types reads it).
# comp_off: taken from comp-off credits (worked a holiday / weekly off);
# short: hourly "short leave" from the monthly allowance, no day balance.
LEAVE_TYPES = ("sick", "casual", "earned", "comp_off", "short", "wfh")   # wfh: work from home (no balance)
DAY_LEAVE_TYPES = ("sick", "casual", "earned")      # the built-ins with a yearly day balance
# pending_hr: the manager approved; a long or unpaid leave also needs HR
LEAVE_STATUSES = ("pending", "pending_hr", "approved", "rejected", "cancelled")   # 37 A1: cancelled
HALF_DAYS = ("first", "second")   # a half-day leave: which half of the shift is taken off

LEAVE_DEFAULTS = {
    "sick":    6,
    "casual":  12,
    "earned":  15,
}

# 38 A: what a leave type is (HR adds yearly / per_event / none; the other three are the built-ins' own flows)
TYPE_KINDS = ("yearly", "per_event", "none", "comp_off", "short", "wfh")
HR_KINDS = ("yearly", "per_event", "none")
DAY_BASES = ("working", "calendar")
PAY_RULES = {"full": 1.0, "half": 0.5, "unpaid": 0.0}
OVER_BALANCE = ("refuse", "lop")
# 38 C: eligibility and the event a request names
HOLIDAY_RULES = ("charged", "skipped")
GENDERS = ("female", "male")
EVENTS = ("delivery", "birth", "adoption", "death", "marriage")
REDUCED_REASONS = ("third_child", "adoption", "commissioning")


class LeaveType(Base):
    """38 A: a kind of leave, built-in or HR's own, for every entity or one."""
    __tablename__ = "leave_types"

    id               = Column(Integer, primary_key=True, index=True)
    code             = Column(String(20), nullable=False, unique=True)     # fixed once used: history keeps it
    names            = Column(JSON, nullable=False, default=dict)         # {"en": "Marriage Leave", "hi": ...}
    entity_id        = Column(Integer, ForeignKey("legal_entities.id"), nullable=True, index=True)   # null: all
    kind             = Column(String(10), nullable=False, default="yearly")
    days             = Column(Float, nullable=True)                       # a year (yearly) / a time (per_event)
    day_basis        = Column(String(10), nullable=False, default="working")
    pay              = Column(String(10), nullable=False, default="full")  # after the tiers, if any
    pay_tiers        = Column(JSON, nullable=True)                        # [{"days": 45, "share": 1}, ...] per request
    over_balance     = Column(String(10), nullable=False, default="lop")
    half_day_allowed = Column(Boolean, nullable=False, default=True)
    carry_cap        = Column(Float, nullable=True)                       # null: built-ins follow the setting
    encashable       = Column(Boolean, nullable=False, default=False)
    needs_hr         = Column(Boolean, nullable=False, default=False)     # HR approves after the manager, always
    muster_code      = Column(String(8), nullable=True)
    hide_from_team   = Column(Boolean, nullable=False, default=False)
    builtin          = Column(Boolean, nullable=False, default=False)
    active           = Column(Boolean, nullable=False, default=True)
    sort             = Column(Integer, nullable=False, default=100)
    holidays         = Column(String(10), nullable=False, default="charged")    # 38 C: charged / skipped
    gender           = Column(String(10), nullable=True)                         # female / male: who it is for
    min_service_days = Column(Integer, nullable=True)
    times_per_service = Column(Integer, nullable=True)                           # Hajj: once
    worked_days_12m  = Column(Integer, nullable=True)                            # days worked in the 12 months before
    event            = Column(String(12), nullable=True)                         # the request names its date
    reduced_days     = Column(Float, nullable=True)                              # third child, adoption, commissioning
    preset           = Column(String(30), nullable=True)                         # the statutory preset it came from
    created_by       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at       = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at       = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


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
    # 38 C: the event's day, the shorter entitlement asked for, and warnings / HR's override
    event_date     = Column(Date, nullable=True)
    reduced_reason = Column(String(20), nullable=True)
    eligibility    = Column(JSON, nullable=True)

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
