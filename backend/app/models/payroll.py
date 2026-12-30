from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base


class PayrollRecord(Base):
    __tablename__ = "payroll_records"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False, index=True)
    month = Column(Integer, nullable=False)
    year = Column(Integer, nullable=False)
    active_hours = Column(Float, default=0.0)
    expected_hours = Column(Float, default=160.0)
    basic_salary  = Column(Float, default=0.0)
    hra           = Column(Float, default=0.0)
    overtime_pay  = Column(Float, default=0.0)
    gross_salary  = Column(Float, default=0.0)
    bonus         = Column(Float, default=0.0)
    employee_pf = Column(Float, default=0.0)
    employer_pf = Column(Float, default=0.0)
    esi = Column(Float, default=0.0)
    tds = Column(Float, default=0.0)
    deductions      = Column(Float, default=0.0)
    tax             = Column(Float, default=0.0)   # legacy — kept for old records
    leave_deduction = Column(Float, default=0.0)
    lop_days        = Column(Float, default=0)        # unpaid days: absent, unpaid leave (halves count 0.5)
    # Pay by day (from 11 Nov 2026): basic = salary x paid_days / days_in_month
    paid_days       = Column(Float, nullable=True)
    days_in_month   = Column(Integer, nullable=True)
    late_days       = Column(Integer, nullable=True)
    late_deduction  = Column(Float, nullable=True)    # the basic pay the late arrivals cost
    # Contract staff: how this month was paid, and by which agency
    pay_basis       = Column(String(10), nullable=True)   # monthly / daily / hourly
    pay_rate        = Column(Float, nullable=True)
    agency_id       = Column(Integer, ForeignKey("agencies.id", ondelete="SET NULL"), nullable=True)
    is_contractor   = Column(Boolean, nullable=True)      # a contractor statement: no PF / ESI / TDS
    currency        = Column(String(3), nullable=True)    # the entity's currency (null = INR, before Phase 6)
    # Phase 6 B (India): state taxes, itemised deductions, loan recovery, minimum wage
    professional_tax = Column(Float, nullable=True)
    lwf_employee    = Column(Float, nullable=True)
    lwf_employer    = Column(Float, nullable=True)
    loan_recovery   = Column(Float, nullable=True)
    deduction_items = Column(JSON, nullable=True)     # [{"kind", "label", "amount"}]; their sum is in deductions
    overtime_hours  = Column(Float, nullable=True)    # paid overtime hours
    unapproved_ot_hours = Column(Float, nullable=True)  # worked, not approved before: not paid (factory)
    min_wage        = Column(Float, nullable=True)    # the state minimum for their grade (same basis as the pay)
    below_min_wage  = Column(Boolean, nullable=True)
    # Phase 6 C (Gulf): allowances by day, social insurance (GOSI / GPSSA), the air ticket accrual
    allowance_items = Column(JSON, nullable=True)     # [{"kind", "label", "amount"}]
    allowances_total = Column(Float, nullable=True)
    social_employee = Column(Float, nullable=True)
    social_employer = Column(Float, nullable=True)
    social_items    = Column(JSON, nullable=True)     # [{"label", "employee", "employer"}]
    air_ticket_accrual = Column(Float, nullable=True)
    # Phase 7 D: piece-rate pay (pay basis "piece") or production incentive above target
    production_pay   = Column(Float, nullable=True)
    production_items = Column(JSON, nullable=True)     # [{"code", "name", "good", "rejected", "pay"}]
    # Phase 14 A: approved expense claims paid with this month (not taxed: outside gross, added to net)
    reimbursement    = Column(Float, nullable=True)
    reimbursement_items = Column(JSON, nullable=True)  # [{"claim_id", "label", "amount"}]
    # Phase 15 D: salary arrears of a pay change dated in months already paid (inside gross, taxable)
    arrears          = Column(Float, nullable=True)
    arrears_items    = Column(JSON, nullable=True)     # [{"job_change_id", "label", "amount", "months"}]
    # Roadmap 26 D: the salary structure's lines (besides basic and HRA) and the employer's part of the CTC
    structure_id     = Column(Integer, ForeignKey("salary_structures.id", ondelete="SET NULL"), nullable=True)
    earning_items    = Column(JSON, nullable=True)     # [{"code", "label", "amount", "wage", "pf", "esi"}]
    employer_items   = Column(JSON, nullable=True)     # [{"code", "label", "amount"}]
    employer_esi     = Column(Float, nullable=True)    # 3.25 % of ESI wages (everyone in India with ESI)
    pf_wages         = Column(Float, nullable=True)    # structure: the PF wage lines + arrears of them (ECR)
    esi_wages        = Column(Float, nullable=True)    # structure: gross less the lines not in ESI wages
    # Roadmap 26 G: the month's one-time inputs (bonus inputs go into bonus) and a paid-days correction
    input_items      = Column(JSON, nullable=True)     # [{"id", "kind", "label", "amount"}]
    paid_days_adjustment = Column(Float, nullable=True)
    paid_days_note   = Column(String(200), nullable=True)
    # Roadmap 26 F: held = out of the bank / pay files until released; released = paid by the released file
    payment_status   = Column(String(10), nullable=True)
    released_at      = Column(DateTime, nullable=True)
    # Roadmap 26 E: an off-cycle payslip (a bonus run, arrears now, a correction) besides the regular one
    run_kind         = Column(String(10), nullable=False, default="regular", server_default="regular")
    offcycle_id      = Column(Integer, ForeignKey("offcycle_runs.id", ondelete="CASCADE"), nullable=True, index=True)
    label            = Column(String(120), nullable=True)
    pay_date         = Column(Date, nullable=True)
    # Roadmap 26 A: paid by a payment batch (the bank's reference: UTR)
    paid_at          = Column(DateTime, nullable=True)
    payment_ref      = Column(String(40), nullable=True)
    net_salary     = Column(Float, default=0.0)
    # Run payroll: a computed month is a draft until HR finalises it; a final one
    # is locked (computing again is refused) until HR reopens it. Employees see final ones only.
    status          = Column(String(10), nullable=False, default="draft")    # draft / final
    finalized_at    = Column(DateTime, nullable=True)
    finalized_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    # Phase 7 (§66): who computed it (empty: the automatic run) and who sent it for finalising
    computed_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    sent_by         = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    sent_at         = Column(DateTime, nullable=True)

    employee = relationship("Employee", back_populates="payroll_records", foreign_keys=[employee_id])

    @property
    def employee_name(self) -> str | None:
        return self.employee.name if self.employee else None

    @property
    def employee_email(self) -> str | None:
        return self.employee.email if self.employee else None


class PayrollRun(Base):
    """One "Run payroll": a month computed for everyone (or an entity / a site),
    by HR or by the monthly automatic run. results: one row per person
    [{"employee_id", "name", "record_id", "status": ok / warnings / failed / final, "gross", "net",
      "currency", "warnings": [...], "error"}]."""
    __tablename__ = "payroll_runs"

    id          = Column(Integer, primary_key=True, index=True)
    year        = Column(Integer, nullable=False)
    month       = Column(Integer, nullable=False)
    entity_id   = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True)
    location_id = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True)
    trigger     = Column(String(10), nullable=False, default="manual")      # manual / auto / inputs (26 G)
    only_ids    = Column(JSON, nullable=True)                               # 26 G: just these people (after a sheet)
    status      = Column(String(10), nullable=False, default="running")     # running / done / failed
    total       = Column(Integer, nullable=False, default=0)
    done        = Column(Integer, nullable=False, default=0)
    ok          = Column(Integer, nullable=False, default=0)
    warned      = Column(Integer, nullable=False, default=0)
    failed      = Column(Integer, nullable=False, default=0)
    locked      = Column(Integer, nullable=False, default=0)                # already final: left as they were
    results     = Column(JSON, nullable=False, default=list)
    error       = Column(String(500), nullable=True)
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    started_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    finished_at = Column(DateTime, nullable=True)


OFFCYCLE_KINDS = ("bonus", "arrears", "reimbursement", "correction")
OFFCYCLE_LABELS = {"bonus": "Bonus", "arrears": "Arrears now", "reimbursement": "Expense claims now",
                   "correction": "Correction"}


class OffCycleRun(Base):
    """Roadmap 26 E: an off-cycle payroll: one kind, a label, a pay date, in a payroll month; its people are
    PayrollRecords with run_kind "off_cycle" and this offcycle_id. draft -> final (reopen as the monthly ones)."""
    __tablename__ = "offcycle_runs"

    id           = Column(Integer, primary_key=True, index=True)
    kind         = Column(String(15), nullable=False)
    label        = Column(String(120), nullable=False)
    year         = Column(Integer, nullable=False)
    month        = Column(Integer, nullable=False)
    pay_date     = Column(Date, nullable=False)
    entity_id    = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True)
    status       = Column(String(10), nullable=False, default="draft")        # draft / final
    notes        = Column(String(500), nullable=True)
    created_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)
    finalized_at = Column(DateTime, nullable=True)
    finalized_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    computed_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)   # Phase 7
    sent_by      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    sent_at      = Column(DateTime, nullable=True)


class YtdFigure(Base):
    """Roadmap 28 P: a month the old payroll paid this financial year (a mid-year switch): counted in the TDS
    projection, the 80C / PT deductions and Form 130, never in the statutory dues."""
    __tablename__ = "ytd_figures"
    __table_args__ = (UniqueConstraint("employee_id", "year", "month", name="uq_ytd_figure"),)

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    year        = Column(Integer, nullable=False)
    month       = Column(Integer, nullable=False)
    gross       = Column(Float, nullable=False, default=0.0)
    basic       = Column(Float, nullable=False, default=0.0)
    hra         = Column(Float, nullable=False, default=0.0)
    pf          = Column(Float, nullable=False, default=0.0)
    esi         = Column(Float, nullable=False, default=0.0)
    pt          = Column(Float, nullable=False, default=0.0)
    tds         = Column(Float, nullable=False, default=0.0)
    social_items = Column(JSON, nullable=True)       # §83: a Jamaican month's lines, as on a payslip (P45, P24, S02)
    source      = Column(String(120), nullable=True)
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)

