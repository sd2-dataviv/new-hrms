"""
Phase 15 D: effective-dated job changes, pay grades and pay revision cycles.

  PayGrade         a pay band: monthly min / mid / max in a currency (an entity's, or all entities')
  JobChange        one change to a person's job or pay from a date, with the values before and after:
                   pending → approved → applied (or rejected / cancelled). HR's direct edits on the
                   employee page are recorded too (kind "edit", applied at once) so the history is whole.
                   A change dated in a month already paid (final) leaves arrears for the next payroll.
  PayRevision      a revision cycle: who is in it, a budget, a merit matrix (rating × band position)
                   draft → open (managers propose) → review (HR) → approved → applied
  PayRevisionLine  one person in a cycle: their pay now, rating, the guideline %, the proposal,
                   an optional promotion and a one-time bonus paid with a chosen payroll month
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base

KINDS = ("promotion", "transfer", "role_change", "pay_change", "grade_change", "manager_change", "edit",
         "rehire")                       # roadmap 21: recorded by Rehire only (not proposed)
STATUSES = ("pending", "approved", "applied", "rejected", "cancelled")
# the employee fields a job change may set (the before / after JSON keys)
FIELDS = ("designation", "department", "location_id", "division_id", "reporting_manager_id", "grade_id",
          "pay_basis", "monthly_salary", "pay_rate")
PAY_FIELDS = ("pay_basis", "monthly_salary", "pay_rate")
REVISION_STATUSES = ("draft", "open", "review", "approved", "applied")
DEFAULT_MATRIX = {"1": {"below_mid": 0.0, "at_or_above_mid": 0.0},
                  "2": {"below_mid": 2.0, "at_or_above_mid": 1.0},
                  "3": {"below_mid": 6.0, "at_or_above_mid": 4.0},
                  "4": {"below_mid": 10.0, "at_or_above_mid": 8.0},
                  "5": {"below_mid": 14.0, "at_or_above_mid": 12.0}}


class PayGrade(Base):
    __tablename__ = "pay_grades"

    id         = Column(Integer, primary_key=True, index=True)
    name       = Column(String(60), nullable=False)
    entity_id  = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True, index=True)  # null = all
    currency   = Column(String(3), nullable=False, default="INR")
    min_pay    = Column(Float, nullable=False, default=0.0)        # monthly
    mid_pay    = Column(Float, nullable=False, default=0.0)
    max_pay    = Column(Float, nullable=False, default=0.0)
    level      = Column(Integer, nullable=True)        # §80: seniority (higher = more senior), for "this level and above"
    is_active  = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class JobChange(Base):
    __tablename__ = "job_changes"

    id             = Column(Integer, primary_key=True, index=True)
    employee_id    = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    kind           = Column(String(20), nullable=False)
    effective_date = Column(Date, nullable=False, index=True)
    before         = Column(JSON, nullable=True)                     # {field: value} of the fields changed
    after          = Column(JSON, nullable=False)
    reason         = Column(String(500), nullable=True)
    status         = Column(String(10), nullable=False, default="pending", index=True)
    reject_reason  = Column(String(300), nullable=True)
    proposed_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at     = Column(DateTime, nullable=True)
    applied_at     = Column(DateTime, nullable=True)
    source         = Column(String(10), nullable=False, default="manual")      # manual / revision / edit
    revision_id    = Column(Integer, ForeignKey("pay_revisions.id", ondelete="SET NULL"), nullable=True, index=True)
    letter_document_id = Column(Integer, nullable=True)                         # documents.id (the letter)
    # arrears: a change dated in months already paid (final): [{year, month, share, basic, hra, amount}]
    arrears        = Column(JSON, nullable=True)
    arrears_total  = Column(Float, nullable=True)
    arrears_year   = Column(Integer, nullable=True)                  # the payroll month that pays them
    arrears_month  = Column(Integer, nullable=True)
    arrears_record_id = Column(Integer, nullable=True)              # 26 E: paid by this off-cycle payslip
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])


class PayRevision(Base):
    __tablename__ = "pay_revisions"

    id              = Column(Integer, primary_key=True, index=True)
    name            = Column(String(120), nullable=False)
    entity_id       = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True)
    effective_date  = Column(Date, nullable=False)
    currency        = Column(String(3), nullable=False, default="INR")
    budget_kind     = Column(String(10), nullable=False, default="percent")   # percent / amount (monthly)
    budget_value    = Column(Float, nullable=False, default=0.0)
    # {location_ids: [], departments: [], grade_ids: [], joined_before: "YYYY-MM-DD"}
    filters         = Column(JSON, nullable=True)
    exclude_notice  = Column(Boolean, nullable=False, default=True)          # people serving notice left out
    review_cycle_id = Column(Integer, nullable=True)                         # 15 B: the ratings come from it
    matrix          = Column(JSON, nullable=True)                            # {rating: {below_mid, at_or_above_mid}}
    status          = Column(String(10), nullable=False, default="draft", index=True)
    created_by      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    approved_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    approved_at     = Column(DateTime, nullable=True)
    applied_at      = Column(DateTime, nullable=True)
    created_at      = Column(DateTime, nullable=False, default=datetime.utcnow)

    lines = relationship("PayRevisionLine", back_populates="revision", cascade="all, delete-orphan",
                         order_by="PayRevisionLine.id")


class PayRevisionLine(Base):
    __tablename__ = "pay_revision_lines"

    id              = Column(Integer, primary_key=True, index=True)
    revision_id     = Column(Integer, ForeignKey("pay_revisions.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id     = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    pay_basis       = Column(String(10), nullable=False, default="monthly")
    current_pay     = Column(Float, nullable=False, default=0.0)     # monthly salary, or the daily / hourly rate
    grade_id        = Column(Integer, ForeignKey("pay_grades.id", ondelete="SET NULL"), nullable=True)
    compa_ratio     = Column(Float, nullable=True)
    rating          = Column(Integer, nullable=True)
    suggested_pct   = Column(Float, nullable=True)
    proposed_pct    = Column(Float, nullable=True)
    new_pay         = Column(Float, nullable=True)
    new_grade_id    = Column(Integer, ForeignKey("pay_grades.id", ondelete="SET NULL"), nullable=True)
    new_designation = Column(String(100), nullable=True)
    bonus           = Column(Float, nullable=True)
    bonus_year      = Column(Integer, nullable=True)                 # the payroll month it is paid with
    bonus_month     = Column(Integer, nullable=True)
    bonus_paid_year = Column(Integer, nullable=True)                 # stamped when a payroll included it
    bonus_paid_month = Column(Integer, nullable=True)
    comment         = Column(String(300), nullable=True)
    proposed_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    proposed_at     = Column(DateTime, nullable=True)
    job_change_id   = Column(Integer, ForeignKey("job_changes.id", ondelete="SET NULL"), nullable=True)

    revision = relationship("PayRevision", back_populates="lines")
    employee = relationship("Employee", foreign_keys=[employee_id])
