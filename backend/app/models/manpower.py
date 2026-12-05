"""
34 B: manpower planning and the headcount budget.

  HeadcountPlan      one financial year of one legal entity; draft -> submitted -> approved (locked).
                     A change after approval is a new version (parent_id); the old one is kept (superseded).
  HeadcountPlanLine  department x site x designation: planned heads per month (12) or quarter (4) and the
                     budgeted monthly cost (CTC) per head

No column here is named employee_id (org_scope would treat it as an employee's row).
"""
from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base

PLAN_STATUSES = ("draft", "submitted", "approved", "superseded")
GRANULARITY = ("month", "quarter")


class HeadcountPlan(Base):
    __tablename__ = "headcount_plans"
    __table_args__ = (UniqueConstraint("entity_id", "fy_start", "version", name="uq_headcount_plan_version"),)

    id            = Column(Integer, primary_key=True, index=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    fy_start      = Column(Integer, nullable=False)                  # the calendar year the FY starts in
    start_month   = Column(Integer, nullable=False, default=4)       # 4 = April (India), 1 = January (Gulf)
    granularity   = Column(String(8), nullable=False, default="month")
    name          = Column(String(120), nullable=True)
    status        = Column(String(12), nullable=False, default="draft", index=True)
    version       = Column(Integer, nullable=False, default=1)
    parent_id     = Column(Integer, ForeignKey("headcount_plans.id", ondelete="SET NULL"), nullable=True)
    currency      = Column(String(3), nullable=True)
    note          = Column(Text, nullable=True)
    approval      = Column(JSON, nullable=True)       # {"levels": [...], "step": n, "history": [...]}
    submitted_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    submitted_at  = Column(DateTime, nullable=True)
    approved_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    approved_at   = Column(DateTime, nullable=True)
    locked_at     = Column(DateTime, nullable=True)
    decision_note = Column(String(500), nullable=True)
    created_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at    = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    lines = relationship("HeadcountPlanLine", back_populates="plan", cascade="all, delete-orphan",
                         order_by="HeadcountPlanLine.id")


class HeadcountPlanLine(Base):
    __tablename__ = "headcount_plan_lines"

    id            = Column(Integer, primary_key=True, index=True)
    plan_id       = Column(Integer, ForeignKey("headcount_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    department_id = Column(Integer, ForeignKey("departments.id", ondelete="SET NULL"), nullable=True)
    location_id   = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True)
    designation   = Column(String(100), nullable=True)               # empty: any designation
    headcount     = Column(JSON, nullable=False, default=list)       # 12 months or 4 quarters, from the FY start
    ctc_monthly   = Column(Float, nullable=False, default=0.0)       # per head
    note          = Column(String(200), nullable=True)

    plan = relationship("HeadcountPlan", back_populates="lines")
