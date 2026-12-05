"""Roadmap 35 B: the security controls (ISO 27001 / SOC 2) evidence and registers.

  ControlSnapshot     every night: all the checks, chained by SHA-256 (tamper evident), kept 13 months
  AuditDigest         every day: a hash over that day's audit-log rows, chained to the day before
  ControlAttestation  a check that only a person can confirm (an off-site backup copy, SSO MFA...)
  SecVendor / SecRisk / SecAction / SecReview   the ISMS registers
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Text

from app.core.database import Base

VENDOR_RISKS = ("low", "medium", "high")
TREATMENTS = ("reduce", "accept", "transfer", "avoid")
ACTION_SOURCES = ("audit", "incident", "review", "scan", "risk", "other")
ACTION_STATUSES = ("open", "done", "cancelled")
REVIEW_KINDS = ("internal_audit", "management_review", "pen_test", "scan", "tabletop")
REVIEW_LABELS = {"internal_audit": "Internal audit", "management_review": "Management review",
                 "pen_test": "Penetration test", "scan": "Security scan", "tabletop": "Incident exercise"}


class ControlSnapshot(Base):
    __tablename__ = "control_snapshots"

    id         = Column(Integer, primary_key=True)
    day        = Column(Date, nullable=False, unique=True, index=True)
    results    = Column(JSON, nullable=False, default=list)     # [{key, status, value}]
    passed     = Column(Integer, nullable=False, default=0)
    failed     = Column(Integer, nullable=False, default=0)
    warned     = Column(Integer, nullable=False, default=0)
    manual     = Column(Integer, nullable=False, default=0)
    prev_hash  = Column(String(64), nullable=False)
    hash       = Column(String(64), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class AuditDigest(Base):
    __tablename__ = "audit_digests"

    id         = Column(Integer, primary_key=True)
    day        = Column(Date, nullable=False, unique=True, index=True)
    rows       = Column(Integer, nullable=False, default=0)
    last_id    = Column(Integer, nullable=True)
    prev       = Column(String(64), nullable=False)
    digest     = Column(String(64), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class ControlAttestation(Base):
    __tablename__ = "control_attestations"

    id           = Column(Integer, primary_key=True)
    key          = Column(String(40), nullable=False, index=True)
    note         = Column(String(500), nullable=False)
    confirmed_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    confirmed_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    valid_until  = Column(Date, nullable=False)


class SecVendor(Base):
    __tablename__ = "sec_vendors"

    id               = Column(Integer, primary_key=True)
    name             = Column(String(150), nullable=False)
    service          = Column(String(200), nullable=False)
    data_shared      = Column(String(300), nullable=True)
    dpa_signed_on    = Column(Date, nullable=True)
    certificates     = Column(String(200), nullable=True)        # e.g. "ISO 27001, SOC 2 Type 2"
    cert_expires_on  = Column(Date, nullable=True)
    risk             = Column(String(10), nullable=False, default="medium")
    owner_id         = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    review_due       = Column(Date, nullable=True, index=True)
    last_reviewed_on = Column(Date, nullable=True)
    notes            = Column(Text, nullable=True)
    file_stored      = Column(String(120), nullable=True)        # the DPA, encrypted
    file_name        = Column(String(160), nullable=True)
    is_active        = Column(Boolean, nullable=False, default=True)
    created_by       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at       = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at       = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class SecRisk(Base):
    __tablename__ = "sec_risks"

    id                  = Column(Integer, primary_key=True)
    ref                 = Column(String(20), nullable=True)
    title               = Column(String(200), nullable=False)
    description         = Column(Text, nullable=True)
    asset               = Column(String(150), nullable=True)
    likelihood          = Column(Integer, nullable=False, default=3)       # 1-5
    impact              = Column(Integer, nullable=False, default=3)       # 1-5
    treatment           = Column(String(10), nullable=False, default="reduce")
    controls            = Column(Text, nullable=True)
    owner_id            = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    residual_likelihood = Column(Integer, nullable=True)
    residual_impact     = Column(Integer, nullable=True)
    accepted_by         = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    accepted_at         = Column(DateTime, nullable=True)
    review_due          = Column(Date, nullable=True, index=True)
    status              = Column(String(10), nullable=False, default="open")
    created_by          = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at          = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at          = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class SecAction(Base):
    __tablename__ = "sec_actions"

    id         = Column(Integer, primary_key=True)
    title      = Column(String(200), nullable=False)
    source     = Column(String(10), nullable=False, default="other")
    source_ref = Column(String(100), nullable=True)
    owner_id   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    due_on     = Column(Date, nullable=True, index=True)
    status     = Column(String(10), nullable=False, default="open", index=True)
    evidence   = Column(Text, nullable=True)
    closed_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    closed_at  = Column(DateTime, nullable=True)
    created_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class SecReview(Base):
    __tablename__ = "sec_reviews"

    id            = Column(Integer, primary_key=True)
    kind          = Column(String(20), nullable=False, index=True)
    held_on       = Column(Date, nullable=False, index=True)
    scope         = Column(String(300), nullable=True)
    done_by       = Column(String(150), nullable=True)
    summary       = Column(Text, nullable=True)
    findings_open = Column(Integer, nullable=False, default=0)
    file_stored   = Column(String(120), nullable=True)
    file_name     = Column(String(160), nullable=True)
    created_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
