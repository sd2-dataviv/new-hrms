"""Corrections, timesheet sign-off and TimeGuard reviews (Phase 3).

  AttendanceCorrection  an employee asks for a day's times to be changed; their
                        manager (or HR) approves or rejects it.
  TimesheetSignoff      a month of one employee's attendance, signed off by
                        their manager or HR. While signed, that month refuses
                        edits and corrections; HR can reopen it (the row is
                        deleted, the audit log keeps the history).
  TimeguardReview       what HR / the manager decided about one TimeGuard
                        exception ("ok" = fine, "actioned" = dealt with), by
                        the exception's stable key.
"""
from datetime import datetime

from sqlalchemy import JSON, Column, Date, DateTime, ForeignKey, Integer, String, Text, Time, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base

CORRECTION_STATUSES = ("pending", "approved", "rejected", "cancelled")


class AttendanceCorrection(Base):
    __tablename__ = "attendance_corrections"

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    date        = Column(Date, nullable=False)
    # Proposed times, office local wall-clock; null = no such punch that day.
    login_time  = Column(Time, nullable=True)
    lunch_time  = Column(Time, nullable=True)
    logout_time = Column(Time, nullable=True)
    reason      = Column(Text, nullable=False)
    original    = Column(JSON, nullable=True)   # {"login_time": "09:58", ...} when it was asked
    status      = Column(String(10), nullable=False, default="pending", index=True)
    decided_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at  = Column(DateTime, nullable=True)
    decision_note = Column(Text, nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])
    decider  = relationship("Employee", foreign_keys=[decided_by])


class TimesheetSignoff(Base):
    __tablename__ = "timesheet_signoffs"
    __table_args__ = (UniqueConstraint("employee_id", "year", "month", name="uq_timesheet_signoffs_emp_month"),)

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    year        = Column(Integer, nullable=False)
    month       = Column(Integer, nullable=False)
    signed_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    signed_at   = Column(DateTime, nullable=False, default=datetime.utcnow)
    note        = Column(Text, nullable=True)

    signer = relationship("Employee", foreign_keys=[signed_by])


class TimeguardReview(Base):
    __tablename__ = "timeguard_reviews"

    id          = Column(Integer, primary_key=True, index=True)
    key         = Column(String(120), nullable=False, unique=True)   # timeguard exception key
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    status      = Column(String(10), nullable=False)                 # ok / actioned
    note        = Column(Text, nullable=True)
    reviewed_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    reviewer = relationship("Employee", foreign_keys=[reviewed_by])
