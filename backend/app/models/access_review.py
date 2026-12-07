"""
Roadmap 34 K: the quarterly access review.

  AccessReview       one review: started by Group HR, open until it is signed off (or cancelled)
  AccessReviewItem   one person in it: who confirms (their manager, or HR for HR accounts and people without one),
                     what they had when it started, the decision (keep / remove + the change) and when it was applied
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, String

from app.core.database import Base

REVIEW_STATUSES = ("open", "closed", "cancelled")
DECISIONS = ("keep", "remove")
CHANGES = ("deactivate", "role_employee", "role_manager", "hr_assistant", "hr_payroll", "hr_auditor")


class AccessReview(Base):
    __tablename__ = "access_reviews"

    id               = Column(Integer, primary_key=True, index=True)
    name             = Column(String(120), nullable=False)
    status           = Column(String(10), nullable=False, default="open", index=True)
    started_by       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    started_at       = Column(DateTime, nullable=False, default=datetime.utcnow)
    due_on           = Column(Date, nullable=False)
    closed_by        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    closed_at        = Column(DateTime, nullable=True)
    result           = Column(JSON, nullable=True)            # the signed snapshot
    result_sha256    = Column(String(64), nullable=True)
    signature        = Column(String(64), nullable=True)      # HMAC of the hash, with a key from SECRET_KEY
    last_reminder_on = Column(Date, nullable=True)


class AccessReviewItem(Base):
    __tablename__ = "access_review_items"

    id            = Column(Integer, primary_key=True, index=True)
    review_id     = Column(Integer, ForeignKey("access_reviews.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    name          = Column(String(100), nullable=False)
    email         = Column(String(100), nullable=True)
    role          = Column(String(20), nullable=False)
    hr_role       = Column(String(12), nullable=True)
    hr_role_name  = Column(String(80), nullable=True)          # 28 K: a custom role's name then
    scope         = Column(String(200), nullable=True)
    two_step      = Column(Boolean, nullable=False, default=False)
    last_sign_in  = Column(DateTime, nullable=True)
    reviewer_kind = Column(String(10), nullable=False)         # manager / hr
    reviewer_id   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    decision      = Column(String(10), nullable=True)
    change        = Column(String(20), nullable=True)
    note          = Column(String(300), nullable=True)
    decided_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at    = Column(DateTime, nullable=True)
    applied_at    = Column(DateTime, nullable=True)
