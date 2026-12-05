"""
Roadmap 26 G: a month's one-time pay inputs, kept so every compute and every run pays them.

  PayInput          a one-time earning (bonus / incentive / other) for a person-month
  PayDayAdjustment  a correction to the month's paid days (+ / -, half days) with a reason; attendance
                    itself is not changed. One per person-month.
Deductions stay in compliance.PayDeduction (with its own source column).
"""
from datetime import datetime

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base

INPUT_KINDS = ("bonus", "incentive", "other")
INPUT_LABELS = {"bonus": "Bonus", "incentive": "Incentive", "other": "Other earning"}
SOURCES = ("screen", "sheet")


class PayInput(Base):
    __tablename__ = "pay_inputs"

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    year        = Column(Integer, nullable=False)
    month       = Column(Integer, nullable=False)
    kind        = Column(String(10), nullable=False)
    label       = Column(String(80), nullable=True)
    amount      = Column(Float, nullable=False)
    note        = Column(String(300), nullable=True)
    source      = Column(String(10), nullable=False, default="screen")
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])


class PayDayAdjustment(Base):
    __tablename__ = "pay_day_adjustments"
    __table_args__ = (UniqueConstraint("employee_id", "year", "month", name="uq_pay_day_adjustment"),)

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    year        = Column(Integer, nullable=False)
    month       = Column(Integer, nullable=False)
    days        = Column(Float, nullable=False)
    reason      = Column(String(200), nullable=False)
    source      = Column(String(10), nullable=False, default="screen")
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])


HOLD_KINDS = ("skip", "hold")


class SalaryHold(Base):
    """26 F: skip = not computed for those months (comes back on its own); hold = computed and final, but
    left out of the bank / pay files until HR releases it. to_* null = open-ended (holds only)."""
    __tablename__ = "salary_holds"

    id           = Column(Integer, primary_key=True, index=True)
    employee_id  = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    kind         = Column(String(5), nullable=False)
    from_year    = Column(Integer, nullable=False)
    from_month   = Column(Integer, nullable=False)
    to_year      = Column(Integer, nullable=True)
    to_month     = Column(Integer, nullable=True)
    reason       = Column(String(300), nullable=False)
    source       = Column(String(10), nullable=False, default="screen")
    created_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)
    released_at  = Column(DateTime, nullable=True)
    released_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    release_note = Column(String(300), nullable=True)
    reminded_at  = Column(DateTime, nullable=True)

    employee = relationship("Employee", foreign_keys=[employee_id])
