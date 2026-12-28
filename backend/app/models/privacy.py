"""
Phase 17 C: privacy (India's DPDP Act 2023, the Gulf's data-protection laws).

  ConsentNotice   what is collected and why, per language (en / hi / ar), with purposes
                  [{key, label: {en, hi, ar}, required}]; a version; published (the one in force) or a draft;
                  archived = taken down (nobody is asked any more)
  ConsentRecord   one person's "I agree" to one notice version: the optional purposes they chose,
                  and when they withdrew which (withdrawn = {purpose: iso time})
  LegalHold       retention skips this person (a dispute, an inspection) until released
  RetentionMark   what the retention job has done to a person, so nothing is removed twice
  DataBreach      the breach log: when found, what and who was affected, when the Board and the people were told
  PrivacyRequest  §77: a data request (access, correction, deletion, objection) with its due day and outcome
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint

from app.core.database import Base


class ConsentNotice(Base):
    __tablename__ = "consent_notices"

    id           = Column(Integer, primary_key=True, index=True)
    version      = Column(Integer, nullable=False, unique=True)
    title        = Column(JSON, nullable=False, default=dict)          # {en, hi, ar}
    body         = Column(JSON, nullable=False, default=dict)          # {en, hi, ar}: the notice text
    purposes     = Column(JSON, nullable=False, default=list)          # [{key, label: {en, hi, ar}, required}]
    status       = Column(String(10), nullable=False, default="draft", index=True)   # draft / published / archived
    published_at = Column(DateTime, nullable=True)
    published_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    archived_at  = Column(DateTime, nullable=True)
    created_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at   = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class ConsentRecord(Base):
    __tablename__ = "consent_records"
    __table_args__ = (UniqueConstraint("employee_id", "notice_id", name="uq_consent_record"),)

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    notice_id   = Column(Integer, ForeignKey("consent_notices.id", ondelete="CASCADE"), nullable=False, index=True)
    version     = Column(Integer, nullable=False)
    language    = Column(String(5), nullable=True)
    purposes    = Column(JSON, nullable=False, default=list)       # the optional purposes chosen (keys)
    withdrawn   = Column(JSON, nullable=True)                      # {purpose key: iso time withdrawn}
    accepted_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    withdrawn_at = Column(DateTime, nullable=True)                 # the last withdrawal
    ip_address  = Column(String(45), nullable=True)


class LegalHold(Base):
    __tablename__ = "legal_holds"

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    reason      = Column(String(300), nullable=False)
    active      = Column(Boolean, nullable=False, default=True, index=True)
    placed_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    placed_at   = Column(DateTime, nullable=False, default=datetime.utcnow)
    released_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    released_at = Column(DateTime, nullable=True)


class RetentionMark(Base):
    __tablename__ = "retention_marks"
    __table_args__ = (UniqueConstraint("employee_id", "kind", name="uq_retention_mark"),)

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    kind        = Column(String(20), nullable=False)     # anonymised / pay_purged
    counts      = Column(JSON, nullable=True)            # what was removed (counts only, never values)
    done_at     = Column(DateTime, nullable=False, default=datetime.utcnow)


class DataBreach(Base):
    __tablename__ = "data_breaches"

    id                   = Column(Integer, primary_key=True, index=True)
    found_at             = Column(DateTime, nullable=False)
    title                = Column(String(200), nullable=False)
    description          = Column(Text, nullable=False)
    data_affected        = Column(JSON, nullable=False, default=list)     # e.g. ["phone", "bank_account"]
    people_count         = Column(Integer, nullable=False, default=0)
    people_ids           = Column(JSON, nullable=True)                    # employee ids, when known
    severity             = Column(String(10), nullable=False, default="medium")   # low / medium / high
    reported_to_board_at = Column(DateTime, nullable=True)   # India: the Data Protection Board
    people_told_at       = Column(DateTime, nullable=True)
    actions              = Column(Text, nullable=True)
    status               = Column(String(10), nullable=False, default="open")     # open / closed
    kind                 = Column(String(10), nullable=False, default="privacy")  # 35 B: privacy / security / both
    created_by           = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at           = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at           = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


REQUEST_KINDS = ("access", "correction", "deletion", "objection", "other")
REQUEST_STATUSES = ("open", "in_progress", "done", "refused")


class PrivacyRequest(Base):
    """§77: one data request. An employee files it in the app, or HR records one that came by mail or letter
    (then `employee_id` may be empty: someone outside, e.g. a former applicant)."""
    __tablename__ = "privacy_requests"

    id                = Column(Integer, primary_key=True, index=True)
    kind              = Column(String(12), nullable=False)
    employee_id       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    requester_name    = Column(String(120), nullable=False)
    requester_contact = Column(String(150), nullable=True)
    details           = Column(Text, nullable=False)
    channel           = Column(String(10), nullable=False, default="app")     # app / email / letter / in_person
    received_at       = Column(DateTime, nullable=False, default=datetime.utcnow)
    due_on            = Column(Date, nullable=False, index=True)
    extended_to       = Column(Date, nullable=True)
    extension_reason  = Column(String(300), nullable=True)
    status            = Column(String(12), nullable=False, default="open", index=True)
    owner_id          = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    outcome           = Column(Text, nullable=True)
    history           = Column(JSON, nullable=False, default=list)            # [{at, by, action, note}]
    closed_at         = Column(DateTime, nullable=True)
    closed_by         = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_by        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at        = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at        = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
