"""
India factory compliance (Phase 6 B). Every rate is data, kept here so HR (with
the client's compliance advisor) can change it without a code change:

  StatutoryRate      Professional Tax slabs and Labour Welfare Fund amounts, per state
  EmployeeStatutory  a person's UAN, ESIC IP number, PAN and bank account (NEFT file)
  EmployeeLoan       an advance or a loan, recovered in monthly instalments by payroll
  LoanRecovery       what one month's payroll recovered of a loan
  PayDeduction       a one-off deduction for a month: canteen, uniform, fine, damage, other
  ContractorChallan  an agency's PF / ESI challan for a month, with the uploaded file
  FinalSettlement    full & final on exit: the last salary, leave encashment, gratuity, recoveries

Minimum wages and overtime approvals are in models/org.py.
"""
from datetime import datetime

from sqlalchemy import JSON, Column, Date, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from app.core.fieldcrypt import SealedJSON, SealedString   # 28 O: encrypted in the database
from sqlalchemy.orm import relationship

from app.core.database import Base

STATUTORY_KINDS = ("pt", "lwf")
DEDUCTION_KINDS = ("canteen", "uniform", "fine", "damage", "other", "shortage")   # §80: a cashier's shortage
DEDUCTION_LABELS = {"canteen": "Canteen", "uniform": "Uniform", "fine": "Fine", "damage": "Damage or loss",
                    "other": "Other", "shortage": "Cash shortage"}
LOAN_KINDS = ("advance", "loan")
SETTLEMENT_REASONS = ("resignation", "termination", "retirement", "death", "end_of_contract", "other")


class StatutoryRate(Base):
    """kind "pt": {"slabs": [{"upto": 7500, "amount": 0}, {"upto": null, "amount": 200, "february": 300}]}
    (monthly gross; the first slab whose upto is at least the gross; null = no upper limit).
    kind "lwf": {"employee": 25, "employer": 75, "months": [6, 12]} (deducted in those months)."""
    __tablename__ = "statutory_rates"
    __table_args__ = (UniqueConstraint("kind", "state", "effective_from", name="uq_statutory_rate"),)

    id             = Column(Integer, primary_key=True, index=True)
    kind           = Column(String(10), nullable=False)
    state          = Column(String(40), nullable=False)
    effective_from = Column(Date, nullable=False)
    data           = Column(JSON, nullable=False, default=dict)
    notes          = Column(String(300), nullable=True)
    source_url     = Column(String(400), nullable=True)                    # 28 J
    confirmed_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    confirmed_at   = Column(DateTime, nullable=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)


class PtExemption(Base):
    """28 J: a person who pays no professional tax (disability, senior citizen, ...) between dates."""
    __tablename__ = "pt_exemptions"

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    reason      = Column(String(20), nullable=False)       # disability / senior_citizen / armed_forces / ...
    valid_from  = Column(Date, nullable=False)
    valid_to    = Column(Date, nullable=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    note        = Column(String(300), nullable=True)
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)


class EmployeeStatutory(Base):
    __tablename__ = "employee_statutory"

    id           = Column(Integer, primary_key=True, index=True)
    employee_id  = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, unique=True)
    # §66 phase 6: the ID numbers sealed (deterministic, so an exact match still finds them)
    uan          = Column(SealedString(200), nullable=True)      # PF Universal Account Number (12 digits)
    pf_number    = Column(SealedString(200), nullable=True)
    esic_ip      = Column(SealedString(200), nullable=True)      # ESIC insurance number (10 digits)
    pan          = Column(SealedString(200), nullable=True)
    bank_name    = Column(String(100), nullable=True)
    bank_account = Column(SealedString(200), nullable=True)
    bank_ifsc    = Column(String(11), nullable=True)
    payment_mode = Column(String(10), nullable=False, default="bank")   # bank / cash
    # Phase 6 C (Gulf WPS): the MOHRE labour card personal no. (UAE) or Iqama / national ID (KSA),
    # the IBAN and the bank's routing (agent) code
    wps_person_id     = Column(SealedString(200), nullable=True)
    iban              = Column(SealedString(200), nullable=True)
    bank_routing_code = Column(String(9), nullable=True)
    bank_changed_at   = Column(DateTime, nullable=True)     # Phase 14 F: payroll flags a change in the month
    # §79 (Jamaica): the Taxpayer Registration Number (9 digits) and the NIS number, sealed like PAN and UAN
    trn               = Column(SealedString(200), nullable=True)
    nis_number        = Column(SealedString(200), nullable=True)
    # Roadmap 26 A: the RazorpayX contact / fund account made for this bank account (again when it changes)
    rzp_contact_id      = Column(String(40), nullable=True)
    rzp_fund_account_id = Column(String(40), nullable=True)
    bank_hash           = Column(String(64), nullable=True)
    bank_verified_at    = Column(DateTime, nullable=True)
    bank_name_at_bank   = Column(String(120), nullable=True)
    updated_at   = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class EmployeeLoan(Base):
    __tablename__ = "employee_loans"

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    kind        = Column(String(10), nullable=False, default="advance")
    amount      = Column(Float, nullable=False)
    instalment  = Column(Float, nullable=False)
    start_year  = Column(Integer, nullable=False)
    start_month = Column(Integer, nullable=False)
    status      = Column(String(10), nullable=False, default="active")   # active / closed / cancelled
    reason      = Column(String(300), nullable=True)
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)

    employee   = relationship("Employee", foreign_keys=[employee_id])
    recoveries = relationship("LoanRecovery", back_populates="loan", cascade="all, delete-orphan",
                              order_by="(LoanRecovery.year, LoanRecovery.month)")


class LoanRecovery(Base):
    __tablename__ = "loan_recoveries"
    __table_args__ = (UniqueConstraint("loan_id", "year", "month", "source", name="uq_loan_recovery"),)

    id          = Column(Integer, primary_key=True, index=True)
    loan_id     = Column(Integer, ForeignKey("employee_loans.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    year        = Column(Integer, nullable=False)
    month       = Column(Integer, nullable=False)
    amount      = Column(Float, nullable=False)
    source      = Column(String(12), nullable=False, default="payroll")   # payroll / settlement

    loan = relationship("EmployeeLoan", back_populates="recoveries")


class PayDeduction(Base):
    __tablename__ = "pay_deductions"

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    year        = Column(Integer, nullable=False)
    month       = Column(Integer, nullable=False)
    kind        = Column(String(10), nullable=False)
    amount      = Column(Float, nullable=False)
    note        = Column(String(300), nullable=True)
    source      = Column(String(10), nullable=False, default="screen")     # 26 G: screen / sheet
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])


class ContractorChallan(Base):
    __tablename__ = "contractor_challans"
    __table_args__ = (UniqueConstraint("agency_id", "year", "month", "kind", name="uq_contractor_challan"),)

    id          = Column(Integer, primary_key=True, index=True)
    agency_id   = Column(Integer, ForeignKey("agencies.id", ondelete="CASCADE"), nullable=False, index=True)
    year        = Column(Integer, nullable=False)
    month       = Column(Integer, nullable=False)
    kind        = Column(String(5), nullable=False)          # pf / esi
    challan_no  = Column(String(40), nullable=True)
    amount      = Column(Float, nullable=True)
    paid_on     = Column(Date, nullable=True)
    file_name   = Column(String(200), nullable=True)
    file_path   = Column(String(400), nullable=True)
    uploaded_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)

    agency = relationship("Agency")


class FinalSettlement(Base):
    """items: [{"code", "label", "amount", "detail"}]; amounts paid are positive,
    recoveries negative; total is their sum."""
    __tablename__ = "final_settlements"

    id               = Column(Integer, primary_key=True, index=True)
    employee_id      = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    last_working_day = Column(Date, nullable=False)
    reason           = Column(String(20), nullable=False, default="resignation")
    items            = Column(JSON, nullable=False, default=list)
    total            = Column(Float, nullable=False, default=0.0)
    currency         = Column(String(3), nullable=True)
    status           = Column(String(10), nullable=False, default="draft")   # draft / approved
    notes            = Column(String(500), nullable=True)
    # 48 A4: more leave taken than earned: {days, amount, choice: null / recover / advance / waive, reason, by, by_name, at}
    leave_decision   = Column(JSON, nullable=True)
    payee            = Column(JSON, nullable=True)      # 69: paid to someone else (death: the next of kin)
    created_by       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    approved_by      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at       = Column(DateTime, nullable=False, default=datetime.utcnow)
    approved_at      = Column(DateTime, nullable=True)

    employee = relationship("Employee", foreign_keys=[employee_id])


class StatutoryException(Base):
    """48 A3: someone with no UAN / ESIC IP number in a draft PF / ESIC report: why, who said so, and until when."""
    __tablename__ = "statutory_exceptions"
    __table_args__ = (UniqueConstraint("file", "year", "month", "employee_id", name="uq_statutory_exception"),)

    id          = Column(Integer, primary_key=True, index=True)
    file        = Column(String(10), nullable=False)                    # pf_ecr / esic
    year        = Column(Integer, nullable=False)
    month       = Column(Integer, nullable=False)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    amount      = Column(Float, nullable=False, default=0.0)            # PF / ESI deducted
    reason      = Column(String(300), nullable=False)
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    resolved_at = Column(DateTime, nullable=True)                       # the number was added

    employee = relationship("Employee", foreign_keys=[employee_id])


ALLOWANCE_KINDS = ("housing", "transport", "food", "other", "air_ticket")
ALLOWANCE_LABELS = {"housing": "Housing", "transport": "Transport", "food": "Food", "other": "Other allowance",
                    "air_ticket": "Annual air ticket"}


class EmployeeAllowance(Base):
    """A contract allowance from a date (Phase 6 C): monthly, paid by day like the
    basic; "air_ticket" is the annual ticket's value, accrued 1/12 a month."""
    __tablename__ = "employee_allowances"

    id             = Column(Integer, primary_key=True, index=True)
    employee_id    = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    kind           = Column(String(12), nullable=False)
    amount         = Column(Float, nullable=False)
    effective_from = Column(Date, nullable=False)
    effective_to   = Column(Date, nullable=True)
    note           = Column(String(200), nullable=True)
    created_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)


class AirTicketPayout(Base):
    """An annual air ticket given (or paid in cash): the accrual starts again from here."""
    __tablename__ = "air_ticket_payouts"

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    date        = Column(Date, nullable=False)
    amount      = Column(Float, nullable=False)
    note        = Column(String(200), nullable=True)
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
