"""Phase 12: probation and confirmation.

  ProbationPolicy    per legal entity (and, optionally, employment type): the length, the
                     check-in days (30 / 60 / 90), the longest extension, the notice period
                     during probation, how early the decision is due, and two benefit flags.
                     Seeded per entity from the country (an advisor should confirm them).
  ProbationReview    a check-in (day N) or the decision, due on a date, done by the
                     employee's manager (or HR when there is none). A check-in holds 1-5
                     ratings for attendance, skill, safety and behaviour, a comment, HR's own
                     questions (custom fields of the "probation_review" kind) and the
                     attendance summary from the punches.
  ProbationDecision  the manager's recommendation (confirm / extend / not confirmed) that
                     HR approves or sends back; on approval the employee's status changes
                     and the letter (confirmation / extension) is issued.

The employee sees their status, the end date, the outcome and their letters, never the
ratings or comments (decided by the user, 2026-11-13).
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base

STATUSES = ("probation", "confirmed", "notice", "exited")
OUTCOMES = ("confirm", "extend", "not_confirmed")
RATING_KEYS = ("attendance", "skill", "safety", "behaviour")

# Country defaults (days). An advisor should confirm them; HR can change them per entity.
#   length, longest extension, notice during probation
COUNTRY_DEFAULTS = {
    "IN": (180, 90, 15),     # usually 6 months; extension by letter
    "AE": (180, 0, 14),      # at most 6 months in all; 14 days' notice by the employer
    "SA": (90, 90, 0),       # 90 days, up to 180 with a written agreement
    "QA": (180, 0, 3),       # at most 6 months
    "KW": (100, 0, 0),       # at most 100 days
    "OM": (90, 0, 7),        # at most 3 months
    "BH": (90, 90, 1),       # 3 to 6 months
    "JM": (90, 90, 14),      # §82: the Onboarding SOP's 90 days; two weeks' notice as in the law
}
DEFAULT_CHECKINS = [30, 60, 90]


class ProbationPolicy(Base):
    __tablename__ = "probation_policies"

    id                 = Column(Integer, primary_key=True, index=True)
    entity_id          = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=True, index=True)
    employment_type    = Column(String(20), nullable=True)          # null: every type
    length_days        = Column(Integer, nullable=False, default=180)
    checkin_days       = Column(JSON, nullable=False, default=lambda: list(DEFAULT_CHECKINS))
    max_extension_days = Column(Integer, nullable=False, default=90)
    notice_days        = Column(Integer, nullable=False, default=15)
    decision_lead_days = Column(Integer, nullable=False, default=7)
    early_reminder_days = Column(Integer, nullable=False, default=0)            # §77: told N days before the decision; 0 = off
    leave_after_confirmation = Column(Boolean, nullable=False, default=False)   # earned leave only once confirmed
    loans_after_confirmation = Column(Boolean, nullable=False, default=False)
    is_active          = Column(Boolean, nullable=False, default=True)
    updated_at         = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class ProbationReview(Base):
    __tablename__ = "probation_reviews"

    id            = Column(Integer, primary_key=True, index=True)
    employee_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    kind          = Column(String(10), nullable=False)               # checkin / decision
    day_no        = Column(Integer, nullable=True)                   # check-ins: 30, 60, 90
    due_date      = Column(Date, nullable=False, index=True)
    status        = Column(String(12), nullable=False, default="open", index=True)   # open / submitted / cancelled
    ratings       = Column(JSON, nullable=True)                      # {attendance: 1-5, skill, safety, behaviour}
    answers       = Column(JSON, nullable=True)                      # HR's own questions
    comment       = Column(Text, nullable=True)
    attendance    = Column(JSON, nullable=True)                      # the summary when it was submitted
    note          = Column(String(500), nullable=True)               # HR's note when a decision was sent back
    submitted_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    submitted_at  = Column(DateTime, nullable=True)
    reminded      = Column(Integer, nullable=False, default=0)       # 1 due-day reminder, 2 escalation
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])


class ProbationDecision(Base):
    __tablename__ = "probation_decisions"

    id             = Column(Integer, primary_key=True, index=True)
    employee_id    = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    review_id      = Column(Integer, ForeignKey("probation_reviews.id", ondelete="SET NULL"), nullable=True)
    outcome        = Column(String(15), nullable=False)              # confirm / extend / not_confirmed
    reason         = Column(String(1000), nullable=True)
    extend_days    = Column(Integer, nullable=True)
    old_end        = Column(Date, nullable=True)
    new_end        = Column(Date, nullable=True)
    status         = Column(String(12), nullable=False, default="pending_hr", index=True)  # pending_hr / approved / sent_back
    recommended_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    recommended_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    decided_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at     = Column(DateTime, nullable=True)
    hr_note        = Column(String(500), nullable=True)
    document_id    = Column(Integer, ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)

    employee = relationship("Employee", foreign_keys=[employee_id])
