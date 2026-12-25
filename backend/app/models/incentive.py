"""
Phase 7 (§66): incentive plans, approved before payroll.

  IncentivePlan         a scheme for one company: cadence (monthly ... yearly), currency; kind production for the
                        shop floor's above-target incentive
  IncentivePlanVersion  from a period's first day: eligibility, measures, formula parts, cap, pro-rata, budget;
                        locked once a run that used it is approved (changes make a new version)
  IncentiveMeasure      a measure's value for a person and period (the sheet; production and ratings are read)
  IncentiveRun          a plan and period worked out: draft -> submitted -> approved (or returned); a correction run
                        pays the difference against the approved ones
  IncentiveLine         one person in a run: eligible or why not, the inputs used, the amount, flags and a note;
                        approved lines become pay inputs
Money in Numeric(16, 3), rounded to the currency's places.
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base

CADENCES = ("monthly", "quarterly", "half_yearly", "yearly")
MONTHS_OF = {"monthly": 1, "quarterly": 3, "half_yearly": 6, "yearly": 12}
PLAN_KINDS = ("standard", "production")
MEASURE_SOURCES = ("sheet", "production", "review")
PART_KINDS = ("per_unit", "slabs", "rating", "percent", "production")
PRORATE = ("days", "full", "none")
RUN_KINDS = ("regular", "correction")
RUN_STATUSES = ("draft", "submitted", "approved", "returned", "cancelled")
LINE_STATUSES = ("ready", "held_back", "approved", "outside_payroll")
FLAGS = ("above_cap", "joiner", "leaver", "on_notice", "no_data", "changed", "negative", "no_open_month")
MONEY = Numeric(16, 3)


class IncentivePlan(Base):
    __tablename__ = "incentive_plans"

    id               = Column(Integer, primary_key=True, index=True)
    entity_id        = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True, index=True)
    name             = Column(String(120), nullable=False)
    code             = Column(String(30), nullable=False, unique=True)
    cadence          = Column(String(12), nullable=False, default="monthly")
    year_start_month = Column(Integer, nullable=False, default=4)
    currency         = Column(String(3), nullable=False, default="INR")
    kind             = Column(String(12), nullable=False, default="standard")
    is_active        = Column(Boolean, nullable=False, default=True)
    created_by       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at       = Column(DateTime, nullable=False, default=datetime.utcnow)

    versions = relationship("IncentivePlanVersion", back_populates="plan", cascade="all, delete-orphan",
                            order_by="IncentivePlanVersion.version")


class IncentivePlanVersion(Base):
    __tablename__ = "incentive_plan_versions"
    __table_args__ = (UniqueConstraint("plan_id", "version", name="uq_incentive_version"),
                      UniqueConstraint("plan_id", "effective_from", name="uq_incentive_version_from"))

    id             = Column(Integer, primary_key=True, index=True)
    plan_id        = Column(Integer, ForeignKey("incentive_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    version        = Column(Integer, nullable=False)
    effective_from = Column(Date, nullable=False)
    eligibility    = Column(JSON, nullable=False, default=dict)   # {grade_ids, department_ids, location_ids, ...}
    measures       = Column(JSON, nullable=False, default=list)   # [{key, name, source, unit, cycle_id?}]
    formula        = Column(JSON, nullable=False, default=dict)   # {parts, multiplier, cap, min_payout, prorate}
    budget         = Column(MONEY, nullable=True)                 # per period, the whole run
    locked_at      = Column(DateTime, nullable=True)
    created_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)

    plan = relationship("IncentivePlan", back_populates="versions")


class IncentiveMeasure(Base):
    __tablename__ = "incentive_measures"
    __table_args__ = (UniqueConstraint("plan_id", "period_start", "employee_id", "measure_key",
                                       name="uq_incentive_measure"),)

    id           = Column(Integer, primary_key=True, index=True)
    plan_id      = Column(Integer, ForeignKey("incentive_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    period_start = Column(Date, nullable=False)
    employee_id  = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    measure_key  = Column(String(30), nullable=False)
    value        = Column(MONEY, nullable=False)
    source       = Column(String(10), nullable=False, default="sheet")
    entered_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    entered_at   = Column(DateTime, nullable=False, default=datetime.utcnow)


class IncentiveRun(Base):
    __tablename__ = "incentive_runs"

    id              = Column(Integer, primary_key=True, index=True)
    plan_id         = Column(Integer, ForeignKey("incentive_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    version_id      = Column(Integer, ForeignKey("incentive_plan_versions.id", ondelete="SET NULL"), nullable=True)
    period_start    = Column(Date, nullable=False)
    period_end      = Column(Date, nullable=False)
    pay_year        = Column(Integer, nullable=False)
    pay_month       = Column(Integer, nullable=False)
    kind            = Column(String(10), nullable=False, default="regular")
    corrects_run_id = Column(Integer, ForeignKey("incentive_runs.id", ondelete="SET NULL"), nullable=True)
    status          = Column(String(10), nullable=False, default="draft", index=True)
    count           = Column(Integer, nullable=False, default=0)
    total           = Column(MONEY, nullable=False, default=0)
    exceptions      = Column(Integer, nullable=False, default=0)
    over_budget     = Column(Boolean, nullable=False, default=False)
    note            = Column(String(500), nullable=True)          # the run's own note (over budget)
    inputs_sha256   = Column(String(64), nullable=True)
    created_by      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at      = Column(DateTime, nullable=False, default=datetime.utcnow)
    calculated_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    calculated_at   = Column(DateTime, nullable=True)
    submitted_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    submitted_at    = Column(DateTime, nullable=True)
    approved_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    approved_at     = Column(DateTime, nullable=True)
    return_note     = Column(String(500), nullable=True)

    plan    = relationship("IncentivePlan")
    version = relationship("IncentivePlanVersion")
    lines   = relationship("IncentiveLine", back_populates="run", cascade="all, delete-orphan",
                           order_by="IncentiveLine.id")


class IncentiveLine(Base):
    __tablename__ = "incentive_lines"

    id           = Column(Integer, primary_key=True, index=True)
    run_id       = Column(Integer, ForeignKey("incentive_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id  = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    eligible     = Column(Boolean, nullable=False, default=True)
    why_not      = Column(String(300), nullable=True)
    measures     = Column(JSON, nullable=True)        # {key: value} used
    base         = Column(JSON, nullable=True)        # {salary, months, days, period_days, factor, parts}
    raw_amount   = Column(MONEY, nullable=False, default=0)
    amount       = Column(MONEY, nullable=False, default=0)
    flags        = Column(JSON, nullable=True)
    note         = Column(String(300), nullable=True)
    changed_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    status       = Column(String(16), nullable=False, default="ready")
    pay_input_id = Column(Integer, ForeignKey("pay_inputs.id", ondelete="SET NULL"), nullable=True, index=True)

    run      = relationship("IncentiveRun", back_populates="lines")
    employee = relationship("Employee", foreign_keys=[employee_id])
