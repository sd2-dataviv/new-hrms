from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base

POLICY_CATEGORIES = ("leave", "salary", "conduct", "benefits", "general")


class HRPolicy(Base):
    __tablename__ = "hr_policies"

    id             = Column(Integer, primary_key=True, index=True)
    policy_name    = Column(String(200), nullable=False)
    category       = Column(String(20), nullable=False, index=True)
    description    = Column(Text, nullable=False)
    effective_date = Column(Date, nullable=True)
    is_active      = Column(Boolean, nullable=False, default=True, index=True)
    created_at     = Column(DateTime, default=datetime.utcnow)
    updated_at     = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    # Phase 14 D: published versions that people acknowledge
    version        = Column(Integer, nullable=False, default=0)              # 0: never published
    require_ack    = Column(Boolean, nullable=False, default=False)
    audience       = Column(JSON, nullable=True)        # {"entities": [], "locations": [], "departments": []}; empty: all
    published_at   = Column(DateTime, nullable=True)
    published_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    file_stored    = Column(String(120), nullable=True)                       # an optional PDF of the policy
    file_name      = Column(String(120), nullable=True)
    last_reminded_at = Column(DateTime, nullable=True)
    # 35 B: sign again after this many months (security policies: 12); empty: once per version
    resign_months  = Column(Integer, nullable=True)


class PolicyAck(Base):
    """Phase 14 D: "I have read and accept this policy", per person per version."""
    __tablename__ = "policy_acks"
    __table_args__ = (UniqueConstraint("policy_id", "version", "employee_id", name="uq_policy_ack"),)

    id              = Column(Integer, primary_key=True, index=True)
    policy_id       = Column(Integer, ForeignKey("hr_policies.id", ondelete="CASCADE"), nullable=False, index=True)
    version         = Column(Integer, nullable=False)
    employee_id     = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    acknowledged_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    ip              = Column(String(64), nullable=True)
    device          = Column(String(200), nullable=True)

    policy = relationship("HRPolicy")
