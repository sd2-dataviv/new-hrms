"""
Roadmap 28 H: contractors and freelancers, their bills, and TDS on them (Income-tax Act 2025, section 393(1)).

  Payee                     a contractor agency (agency_id) or a freelancer / consultant: PAN, type, bank, category
  LowerDeductionCertificate a section 395 certificate: its rate, up to its limit, between its dates
  TdsRate                   the rate and thresholds per tax year, category and payee type (data; an advisor confirms)
  PayeeBill                 a bill: amount before GST, GST, TDS (rate, amount, how it was worked out), net, status
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String
from app.core.fieldcrypt import SealedJSON, SealedString   # 28 O: encrypted in the database
from sqlalchemy.orm import relationship

from app.core.database import Base

PAYEE_TYPES = {"individual": "Individual", "huf": "Hindu undivided family", "firm": "Firm / LLP",
               "company": "Company", "other": "Other"}
CATEGORIES = {"contractor": "Contract work / labour supply", "professional": "Fees for professional services",
              "technical": "Fees for technical services"}
BILL_STATUSES = ("draft", "approved", "paid", "cancelled")


class Payee(Base):
    __tablename__ = "payees"

    id               = Column(Integer, primary_key=True, index=True)
    kind             = Column(String(10), nullable=False, default="freelancer")      # agency / freelancer
    agency_id        = Column(Integer, ForeignKey("agencies.id", ondelete="CASCADE"), nullable=True, unique=True)
    entity_id        = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True)
    name             = Column(String(120), nullable=False)
    pan              = Column(SealedString(200), nullable=True, index=True)      # §66 phase 6: sealed
    payee_type       = Column(String(10), nullable=False, default="individual")
    category         = Column(String(12), nullable=False, default="contractor")
    email            = Column(String(120), nullable=True)
    phone            = Column(String(30), nullable=True)
    gstin            = Column(String(15), nullable=True)
    bank_name        = Column(String(100), nullable=True)
    bank_account     = Column(SealedString(200), nullable=True)
    bank_ifsc        = Column(String(11), nullable=True)
    bank_changed_at  = Column(DateTime, nullable=True)
    rzp_contact_id   = Column(String(40), nullable=True)
    rzp_fund_account_id = Column(String(40), nullable=True)
    bank_hash        = Column(String(64), nullable=True)
    is_active        = Column(Boolean, nullable=False, default=True)
    notes            = Column(String(300), nullable=True)
    created_by       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at       = Column(DateTime, nullable=False, default=datetime.utcnow)

    agency = relationship("Agency")
    certificates = relationship("LowerDeductionCertificate", back_populates="payee", cascade="all, delete-orphan")


class LowerDeductionCertificate(Base):
    __tablename__ = "lower_deduction_certificates"

    id          = Column(Integer, primary_key=True, index=True)
    payee_id    = Column(Integer, ForeignKey("payees.id", ondelete="CASCADE"), nullable=False, index=True)
    number      = Column(String(15), nullable=False)
    rate        = Column(Float, nullable=False)              # % (0 = no deduction)
    limit       = Column(Float, nullable=False)              # the amount it covers
    valid_from  = Column(Date, nullable=False)
    valid_to    = Column(Date, nullable=False)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)

    payee = relationship("Payee", back_populates="certificates")


class TdsRate(Base):
    __tablename__ = "tds_rates"

    id              = Column(Integer, primary_key=True, index=True)
    tax_year        = Column(Integer, nullable=False)        # first year: 2026 = 2026-27
    category        = Column(String(12), nullable=False)
    payee_type      = Column(String(10), nullable=False)     # individual / huf / firm / company / other / any
    rate            = Column(Float, nullable=False)          # %
    single_limit    = Column(Float, nullable=True)           # one bill above this: deducted (None = none)
    yearly_limit    = Column(Float, nullable=True)           # the year's bills above this: deducted
    no_pan_rate     = Column(Float, nullable=False, default=20.0)
    section_code    = Column(String(4), nullable=False)      # Form 140 Annexure 2
    note            = Column(String(200), nullable=True)


class PayeeBill(Base):
    __tablename__ = "payee_bills"

    id            = Column(Integer, primary_key=True, index=True)
    payee_id      = Column(Integer, ForeignKey("payees.id", ondelete="RESTRICT"), nullable=False, index=True)
    entity_id     = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True)
    number        = Column(String(40), nullable=False)
    bill_date     = Column(Date, nullable=False)
    category      = Column(String(12), nullable=False)
    amount        = Column(Float, nullable=False)            # before GST
    gst           = Column(Float, nullable=False, default=0.0)
    tds_rate      = Column(Float, nullable=False, default=0.0)
    tds           = Column(Float, nullable=False, default=0.0)
    tds_working   = Column(JSON, nullable=True)              # {"text", "section_code", "remark", "certificate"}
    override_reason = Column(String(300), nullable=True)
    net           = Column(Float, nullable=False, default=0.0)
    department    = Column(String(100), nullable=True)
    location_id   = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True)
    agency_check  = Column(JSON, nullable=True)              # {"year", "month", "ours", "difference"}
    compliance_override = Column(JSON, nullable=True)        # 36 C: {"by", "by_name", "at", "reason", "missing", "year", "month"}
    file_name     = Column(String(200), nullable=True)
    file_path     = Column(String(400), nullable=True)
    status        = Column(String(10), nullable=False, default="draft")
    note          = Column(String(300), nullable=True)
    created_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    approved_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    approved_at   = Column(DateTime, nullable=True)
    paid_at       = Column(DateTime, nullable=True)
    payment_ref   = Column(String(40), nullable=True)

    payee = relationship("Payee")
