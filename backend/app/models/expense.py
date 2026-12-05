"""
Phase 14 A: expenses and travel.

  TravelRequest   a trip asked for before it happens: where, when, why, how, the estimate and an
                  optional advance. The manager, then HR/Finance approve it; Finance marks the
                  advance paid. The trip's claims are set against the advance; a balance still
                  unsettled 30 days after the trip is recovered in payroll (an EmployeeLoan).
  ExpenseClaim    money back for what the person paid: lines with receipts, checked against the
                  company's expense policy (app setting "expense_policy"). Approved by the manager,
                  then HR/Finance; paid in the next payroll as a non-taxable reimbursement.
  ExpenseLine     one expense: date, category, amount (a foreign currency with its rate), the
                  purpose and merchant, a receipt (photo or PDF), or kilometres for a mileage claim.

Statuses
  claim:  draft → submitted (the manager) → pending_hr → approved → paid (payroll finalised)
          rejected (back to the person, who may edit and send it again) / cancelled
  trip:   submitted → pending_hr → approved → (advance paid) → closed; rejected / cancelled
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base

CATEGORIES = ("travel", "local_conveyance", "mileage", "food", "lodging", "mobile_internet", "medical", "other")
CLAIM_STATUSES = ("draft", "submitted", "pending_hr", "approved", "paid", "rejected", "cancelled")
TRIP_STATUSES = ("submitted", "pending_hr", "approved", "closed", "rejected", "cancelled")
MODES = ("air", "train", "bus", "car", "own_vehicle", "other")
VEHICLES = ("car", "two_wheeler")


class TravelRequest(Base):
    __tablename__ = "travel_requests"

    id              = Column(Integer, primary_key=True, index=True)
    employee_id     = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    from_place      = Column(String(120), nullable=False)
    to_place        = Column(String(120), nullable=False)
    start_date      = Column(Date, nullable=False)
    end_date        = Column(Date, nullable=False)
    purpose         = Column(String(500), nullable=False)
    mode            = Column(String(20), nullable=False, default="train")
    estimated_cost  = Column(Float, nullable=False, default=0.0)
    advance_amount  = Column(Float, nullable=False, default=0.0)     # asked for (0 = none)
    currency        = Column(String(3), nullable=False, default="INR")
    status          = Column(String(20), nullable=False, default="submitted", index=True)

    manager_id      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    manager_by      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    manager_at      = Column(DateTime, nullable=True)
    manager_note    = Column(String(500), nullable=True)
    hr_by           = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    hr_at           = Column(DateTime, nullable=True)
    hr_note         = Column(String(500), nullable=True)

    advance_paid    = Column(Float, nullable=False, default=0.0)     # what Finance actually paid
    advance_paid_at = Column(DateTime, nullable=True)
    advance_paid_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    advance_settled = Column(Float, nullable=False, default=0.0)     # covered by the trip's claims or returned
    advance_returned = Column(Float, nullable=False, default=0.0)    # cash given back (part of advance_settled)
    advance_payment_ref = Column(String(40), nullable=True)          # 28 N: paid through a payment batch
    recovery_loan_id = Column(Integer, ForeignKey("employee_loans.id", ondelete="SET NULL"), nullable=True)
    closed_at       = Column(DateTime, nullable=True)

    created_at      = Column(DateTime, nullable=False, default=datetime.utcnow)
    submitted_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at      = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])
    claims   = relationship("ExpenseClaim", back_populates="trip")


class ExpenseClaim(Base):
    __tablename__ = "expense_claims"

    id              = Column(Integer, primary_key=True, index=True)
    employee_id     = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    title           = Column(String(150), nullable=False)
    trip_id         = Column(Integer, ForeignKey("travel_requests.id", ondelete="SET NULL"), nullable=True, index=True)
    currency        = Column(String(3), nullable=False, default="INR")   # the company's: lines are converted to it
    status          = Column(String(20), nullable=False, default="draft", index=True)
    total           = Column(Float, nullable=False, default=0.0)         # sum of the lines (company currency)
    approved_total  = Column(Float, nullable=True)                       # after HR/Finance's changes
    advance_offset  = Column(Float, nullable=False, default=0.0)         # taken from the trip's advance
    payable         = Column(Float, nullable=True)                       # approved_total - advance_offset
    flags           = Column(JSON, nullable=True)                        # [{code, message, line_id, block}]

    submitted_at    = Column(DateTime, nullable=True)
    manager_id      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    manager_by      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    manager_at      = Column(DateTime, nullable=True)
    manager_note    = Column(String(500), nullable=True)
    hr_by           = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    hr_at           = Column(DateTime, nullable=True)
    hr_note         = Column(String(500), nullable=True)

    payroll_year    = Column(Integer, nullable=True)                     # the payroll it is paid in
    payroll_month   = Column(Integer, nullable=True)
    offcycle_record_id = Column(Integer, nullable=True)                # 26 E: paid by this off-cycle payslip
    paid_at         = Column(DateTime, nullable=True)
    pay_now         = Column(Boolean, nullable=False, default=False)  # 28 N: paid at once, not with the salary
    pay_now_asked   = Column(Boolean, nullable=False, default=False)  # the person asked for it
    paid_via        = Column(String(10), nullable=True)               # payroll / now / settlement / outside
    payment_ref     = Column(String(40), nullable=True)

    created_at      = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at      = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])
    trip     = relationship("TravelRequest", back_populates="claims")
    lines    = relationship("ExpenseLine", back_populates="claim", cascade="all, delete-orphan",
                            order_by="(ExpenseLine.date, ExpenseLine.id)")


class ExpenseLine(Base):
    __tablename__ = "expense_lines"

    id              = Column(Integer, primary_key=True, index=True)
    claim_id        = Column(Integer, ForeignKey("expense_claims.id", ondelete="CASCADE"), nullable=False, index=True)
    date            = Column(Date, nullable=False)
    category        = Column(String(20), nullable=False)
    description     = Column(String(300), nullable=False)                # the purpose
    merchant        = Column(String(120), nullable=True)
    amount          = Column(Float, nullable=False)                      # in `currency`
    currency        = Column(String(3), nullable=False, default="INR")
    rate            = Column(Float, nullable=False, default=1.0)         # 1 unit of `currency` in the claim's
    base_amount     = Column(Float, nullable=False)                      # in the claim's currency
    days            = Column(Integer, nullable=True)                     # the days / nights it covers (null = 1)
    km              = Column(Float, nullable=True)                       # mileage: kilometres ...
    vehicle         = Column(String(20), nullable=True)                  # ... and car / two_wheeler
    approved_amount = Column(Float, nullable=True)                       # HR/Finance: null = as claimed
    hr_note         = Column(String(300), nullable=True)                 # why an amount was cut

    receipt_stored  = Column(String(120), nullable=True)
    receipt_name    = Column(String(120), nullable=True)
    receipt_type    = Column(String(40), nullable=True)
    receipt_size    = Column(Integer, nullable=True)
    receipt_sha256  = Column(String(64), nullable=True, index=True)

    # 34 A: the bill read by AI OCR (services/bill_ocr.py)
    ocr_status      = Column(String(10), nullable=True, index=True)      # pending / read / failed (null = none)
    ocr_fields      = Column(JSON, nullable=True)                        # {read, filled, blank, note, via, ...}
    ocr_text        = Column(Text, nullable=True)
    ocr_tries       = Column(Integer, nullable=False, default=0, server_default="0")
    ocr_at          = Column(DateTime, nullable=True)

    created_at      = Column(DateTime, nullable=False, default=datetime.utcnow)

    claim = relationship("ExpenseClaim", back_populates="lines")
