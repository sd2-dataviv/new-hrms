"""
Roadmap 26 A: paying the salaries: approved payment batches, paid by a bank file or by RazorpayX payouts.

  CompanyBankAccount  per company: the account salaries are paid from, its bank file layout, RazorpayX settings
                      (keys sealed with secretbox), limits per person / batch
  BankFileLayout      a bank's upload layout (columns, separator, header / total rows, payment-type codes)
  PayoutBatch         one source (a month / an off-cycle run / released salaries); made by one pay HR person,
                      approved by another with their 2-step code; mode file or payout
  PayoutLine          one payslip in a batch: amount, masked account, status, RazorpayX ids, UTR
  PayoutResponse      Phase 7: a bank's response file for a batch (stored encrypted), what it matched
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.core.fieldcrypt import SealedString

SOURCES = ("month", "offcycle", "released", "bills", "advances", "claims")
MODES = ("file", "payout")
BATCH_STATUSES = ("draft", "approved", "sending", "sent", "done", "failures", "rejected", "cancelled")
LINE_STATUSES = ("ready", "processing", "paid", "failed", "reversed", "cancelled", "outside")


class CompanyBankAccount(Base):
    __tablename__ = "company_bank_accounts"

    id                  = Column(Integer, primary_key=True, index=True)
    entity_id           = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=True,
                                 unique=True)                         # null = the default company
    account_number      = Column(SealedString(200), nullable=True)                 # §66 phase 6: sealed
    ifsc                = Column(String(11), nullable=True)
    bank_name           = Column(String(100), nullable=True)
    layout_id           = Column(Integer, ForeignKey("bank_file_layouts.id", ondelete="SET NULL"), nullable=True)
    provider            = Column(String(12), nullable=False, default="none")      # none / razorpayx
    rzp_mode            = Column(String(5), nullable=False, default="test")       # test / live
    rzp_key_id          = Column(String(60), nullable=True)
    rzp_key_secret      = Column(String(400), nullable=True)                      # sealed
    rzp_webhook_secret  = Column(String(400), nullable=True)                      # sealed
    rzp_account_number  = Column(SealedString(200), nullable=True)                # the RazorpayX account to pay from
    per_person_limit    = Column(Float, nullable=False, default=500_000.0)
    per_batch_limit     = Column(Float, nullable=False, default=10_000_000.0)
    verify_accounts     = Column(Boolean, nullable=False, default=False)          # penny drop on a new account
    updated_by          = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    updated_at          = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    layout = relationship("BankFileLayout")


class BankFileLayout(Base):
    __tablename__ = "bank_file_layouts"

    id          = Column(Integer, primary_key=True, index=True)
    name        = Column(String(80), nullable=False)
    preset      = Column(String(20), nullable=True)            # generic / hdfc / icici / sbi / axis / kotak
    columns     = Column(JSON, nullable=False, default=list)   # [{"field", "header", "fixed"?}]
    separator   = Column(String(5), nullable=False, default=",")
    header_row  = Column(Boolean, nullable=False, default=True)
    total_row   = Column(Boolean, nullable=False, default=False)
    date_format = Column(String(20), nullable=False, default="%d/%m/%Y")
    file_type   = Column(String(5), nullable=False, default="csv")                # csv / txt / xlsx
    codes       = Column(JSON, nullable=False, default=dict)   # {"same_bank", "neft", "rtgs", "imps"}
    note        = Column(String(300), nullable=True)
    is_active   = Column(Boolean, nullable=False, default=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    response    = Column(JSON, nullable=True)        # Phase 7: the bank's response file columns (see payout_responses)


class PayoutBatch(Base):
    __tablename__ = "payout_batches"

    id              = Column(Integer, primary_key=True, index=True)
    source          = Column(String(10), nullable=False)
    year            = Column(Integer, nullable=True)
    month           = Column(Integer, nullable=True)
    entity_id       = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True)
    location_id     = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True)
    offcycle_id     = Column(Integer, ForeignKey("offcycle_runs.id", ondelete="SET NULL"), nullable=True)
    released_from   = Column(Date, nullable=True)
    released_to     = Column(Date, nullable=True)
    mode            = Column(String(10), nullable=False, default="file")
    status          = Column(String(10), nullable=False, default="draft")
    label           = Column(String(160), nullable=True)
    count           = Column(Integer, nullable=False, default=0)
    total           = Column(Float, nullable=False, default=0.0)
    left_out        = Column(JSON, nullable=True)            # [{employee_id, name, why}] not in the batch
    created_by      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at      = Column(DateTime, nullable=False, default=datetime.utcnow)
    approved_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    approved_at     = Column(DateTime, nullable=True)
    approved_method = Column(String(10), nullable=True)
    sent_at         = Column(DateTime, nullable=True)
    file_name       = Column(String(120), nullable=True)
    cancelled_at    = Column(DateTime, nullable=True)
    note            = Column(String(300), nullable=True)
    # Phase 7 (§66): currency, pay date (the file's value date), the file as made once (stored encrypted)
    currency          = Column(String(3), nullable=False, default="INR", server_default="INR")
    pay_date          = Column(Date, nullable=True)
    file_path         = Column(String(300), nullable=True)
    file_sha256       = Column(String(64), nullable=True)
    file_size         = Column(Integer, nullable=True)
    file_rows         = Column(Integer, nullable=True)
    file_total        = Column(Float, nullable=True)
    file_generated_at = Column(DateTime, nullable=True)
    file_generated_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    rejected_at       = Column(DateTime, nullable=True)
    rejected_reason   = Column(String(300), nullable=True)
    sent_how          = Column(String(12), nullable=True)      # §78 B: manual / response / statement

    lines = relationship("PayoutLine", back_populates="batch", cascade="all, delete-orphan", order_by="PayoutLine.id")
    responses = relationship("PayoutResponse", back_populates="batch", cascade="all, delete-orphan",
                             order_by="PayoutResponse.id")


class PayoutLine(Base):
    __tablename__ = "payout_lines"

    id              = Column(Integer, primary_key=True, index=True)
    batch_id        = Column(Integer, ForeignKey("payout_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    record_id       = Column(Integer, ForeignKey("payroll_records.id", ondelete="SET NULL"), nullable=True, index=True)
    employee_id     = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=True, index=True)
    payee_id        = Column(Integer, ForeignKey("payees.id", ondelete="SET NULL"), nullable=True)      # 28 H
    bill_id         = Column(Integer, ForeignKey("payee_bills.id", ondelete="SET NULL"), nullable=True, index=True)
    advance_id      = Column(Integer, ForeignKey("salary_advances.id", ondelete="SET NULL"), nullable=True,
                             index=True)                                                        # 28 I
    claim_id        = Column(Integer, ForeignKey("expense_claims.id", ondelete="SET NULL"), nullable=True,
                             index=True)                                                        # 28 N
    trip_id         = Column(Integer, ForeignKey("travel_requests.id", ondelete="SET NULL"), nullable=True)
    name            = Column(String(120), nullable=False)
    amount          = Column(Float, nullable=False)
    account_masked  = Column(String(40), nullable=True)
    account_hash    = Column(String(64), nullable=True)
    ifsc            = Column(String(11), nullable=True)
    bank_code       = Column(String(20), nullable=True)      # Phase 7: a Gulf line's bank routing code
    pay_mode        = Column(String(5), nullable=True)       # IMPS / NEFT / RTGS / IFT (same bank)
    flags           = Column(JSON, nullable=True)            # ["bank_changed", "over_limit", "same_account"]
    status          = Column(String(10), nullable=False, default="ready")
    rzp_payout_id   = Column(String(40), nullable=True, index=True)
    utr             = Column(String(40), nullable=True)
    failure_reason  = Column(String(300), nullable=True)
    attempt         = Column(Integer, nullable=False, default=0)
    idempotency_key = Column(String(36), nullable=True)
    paid_at         = Column(DateTime, nullable=True)
    note            = Column(String(300), nullable=True)
    updated_at      = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    batch = relationship("PayoutBatch", back_populates="lines")


class PayoutResponse(Base):
    """Phase 7: a bank's response file: each matched line paid (UTR) or failed (reason); rows not matched kept masked."""
    __tablename__ = "payout_responses"

    id           = Column(Integer, primary_key=True, index=True)
    batch_id     = Column(Integer, ForeignKey("payout_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    file_name    = Column(String(200), nullable=True)
    file_path    = Column(String(300), nullable=True)
    file_sha256  = Column(String(64), nullable=True)
    rows         = Column(Integer, nullable=False, default=0)
    paid         = Column(Integer, nullable=False, default=0)
    failed       = Column(Integer, nullable=False, default=0)
    settled      = Column(Integer, nullable=False, default=0)        # rows for lines already paid or failed
    unmatched    = Column(JSON, nullable=True)                       # [{row, ref, amount, why}], account masked
    rejected_all = Column(Boolean, nullable=False, default=False)
    uploaded_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    uploaded_at  = Column(DateTime, nullable=False, default=datetime.utcnow)

    batch = relationship("PayoutBatch", back_populates="responses")
