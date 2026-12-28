"""
§78 B: the paying account's bank statements read back, so the app sees what the bank debited.

  BankStatement       one uploaded statement (CSV / XLSX export, MT940 or camt.053) of a company's paying account:
                      its SHA-256 (the same file is refused), the account it names (masked), period, balances,
                      the file stored encrypted
  BankStatementEntry  one row of it: value date, debit or credit, amount, reference, narration; its fingerprint is
                      unique, so overlapping statements add nothing twice; what it matched (a payment line, a whole
                      batch, a possible return), by whom (none = automatic) and what that changed
"""
from datetime import datetime

from sqlalchemy import JSON, Column, Date, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint

from app.core.database import Base

MONEY = Numeric(16, 3)
FORMATS = ("csv", "xlsx", "mt940", "camt053")
DIRECTIONS = ("debit", "credit")
MATCH_KINDS = ("none", "line", "batch", "return", "ignored")


class BankStatement(Base):
    __tablename__ = "bank_statements"
    __table_args__ = (UniqueConstraint("entity_id", "sha256", name="uq_bank_statement_file"),)

    id              = Column(Integer, primary_key=True, index=True)
    entity_id       = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True, index=True)
    file_name       = Column(String(200), nullable=True)
    format          = Column(String(8), nullable=False)
    sha256          = Column(String(64), nullable=False)
    file_path       = Column(String(300), nullable=True)
    account_masked  = Column(String(40), nullable=True)
    currency        = Column(String(3), nullable=True)
    period_from     = Column(Date, nullable=True)
    period_to       = Column(Date, nullable=True)
    opening_balance = Column(MONEY, nullable=True)
    closing_balance = Column(MONEY, nullable=True)
    rows            = Column(Integer, nullable=False, default=0)           # entries in the file
    added           = Column(Integer, nullable=False, default=0)           # new ones
    duplicates      = Column(Integer, nullable=False, default=0)           # already read from an earlier statement
    matched         = Column(Integer, nullable=False, default=0)           # matched when it was read
    uploaded_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    uploaded_at     = Column(DateTime, nullable=False, default=datetime.utcnow)


class BankStatementEntry(Base):
    __tablename__ = "bank_statement_entries"

    id             = Column(Integer, primary_key=True, index=True)
    statement_id   = Column(Integer, ForeignKey("bank_statements.id", ondelete="CASCADE"), nullable=False, index=True)
    entity_id      = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True, index=True)
    value_date     = Column(Date, nullable=False, index=True)
    direction      = Column(String(6), nullable=False)                      # debit / credit
    amount         = Column(MONEY, nullable=False)
    currency       = Column(String(3), nullable=True)
    reference      = Column(String(120), nullable=True)
    narration      = Column(String(500), nullable=True)
    balance        = Column(MONEY, nullable=True)
    fingerprint    = Column(String(64), nullable=False, unique=True)        # company + date + amount + text + nth
    match_kind     = Column(String(8), nullable=False, default="none", index=True)
    payout_line_id = Column(Integer, ForeignKey("payout_lines.id", ondelete="SET NULL"), nullable=True, index=True)
    batch_id       = Column(Integer, ForeignKey("payout_batches.id", ondelete="SET NULL"), nullable=True, index=True)
    match_rule     = Column(String(10), nullable=True)                      # reference / utr / total / name / hand
    changes        = Column(JSON, nullable=True)                            # what the match did: ["sent", "paid"]
    matched_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    matched_at     = Column(DateTime, nullable=True)
    note           = Column(String(300), nullable=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)
