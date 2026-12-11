"""
Phase 15 C: OKRs, check-ins, 1:1s and continuous feedback.

  Objective          what a company / department / team / person wants this period; aligned upward
                     (parent_id). Its key results are rows of `goals` (goals.objective_id), so the
                     review cycle scores them like any other goal.
  OkrCheckin         a weekly check-in on an objective: the KR values then, a confidence and a note
  OneOnOne           a manager and a direct report meet; a cadence makes the next one on completion.
                     private_notes are the manager's alone (never sent to the report)
  OneOnOneItem       a shared agenda point or an action item (with an owner), ticked when done
  Feedback           praise (public in the feed by default) or a suggestion (always private)
  FeedbackRequest    "tell me how I did", optionally about one of my objectives; answering makes a Feedback
"""
from datetime import datetime

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base

OBJECTIVE_LEVELS = ("company", "department", "team", "personal")
OBJECTIVE_STATUSES = ("draft", "active", "closed")
CONFIDENCES = ("on_track", "at_risk", "off_track")
CADENCES = ("none", "weekly", "fortnightly", "monthly")
ONE_ON_ONE_STATUSES = ("scheduled", "completed", "cancelled")
ITEM_KINDS = ("agenda", "action")
FEEDBACK_KINDS = ("praise", "suggestion")
REQUEST_STATUSES = ("pending", "answered", "declined")


class Objective(Base):
    __tablename__ = "objectives"

    id            = Column(Integer, primary_key=True, index=True)
    title         = Column(String(200), nullable=False)
    description   = Column(Text, nullable=True)
    level         = Column(String(12), nullable=False, default="personal", index=True)
    owner_id      = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    department_id = Column(Integer, ForeignKey("departments.id", ondelete="SET NULL"), nullable=True, index=True)
    department    = Column(String(100), nullable=True)              # the name, for display
    parent_id     = Column(Integer, ForeignKey("objectives.id", ondelete="SET NULL"), nullable=True, index=True)
    period        = Column(String(20), nullable=True, index=True)   # "Q4 2026"
    start_date    = Column(Date, nullable=True)
    end_date      = Column(Date, nullable=True)
    status        = Column(String(10), nullable=False, default="active", index=True)
    confidence    = Column(String(10), nullable=True)               # from the latest check-in
    last_checkin_at = Column(DateTime, nullable=True)
    created_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at    = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    owner = relationship("Employee", foreign_keys=[owner_id])


class OkrCheckin(Base):
    __tablename__ = "okr_checkins"

    id           = Column(Integer, primary_key=True, index=True)
    objective_id = Column(Integer, ForeignKey("objectives.id", ondelete="CASCADE"), nullable=False, index=True)
    by_id        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    confidence   = Column(String(10), nullable=False)
    note         = Column(Text, nullable=True)
    updates      = Column(JSON, nullable=True)       # [{goal_id, title, from, to}]
    progress     = Column(Float, nullable=True)      # the objective's progress after this check-in
    created_at   = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    by = relationship("Employee", foreign_keys=[by_id])


class OneOnOne(Base):
    __tablename__ = "one_on_ones"

    id               = Column(Integer, primary_key=True, index=True)
    manager_id       = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    report_id        = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    scheduled_at     = Column(DateTime, nullable=False, index=True)     # local wall time, as entered
    duration_minutes = Column(Integer, nullable=False, default=30)
    cadence          = Column(String(12), nullable=False, default="none")
    status           = Column(String(10), nullable=False, default="scheduled", index=True)
    shared_notes     = Column(Text, nullable=True)
    private_notes    = Column(Text, nullable=True)                       # the manager's only
    previous_id      = Column(Integer, ForeignKey("one_on_ones.id", ondelete="SET NULL"), nullable=True)
    completed_at     = Column(DateTime, nullable=True)
    cancel_reason    = Column(String(300), nullable=True)
    cancelled_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    cancelled_at     = Column(DateTime, nullable=True)
    created_by       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at       = Column(DateTime, default=datetime.utcnow, nullable=False)

    manager = relationship("Employee", foreign_keys=[manager_id])
    report  = relationship("Employee", foreign_keys=[report_id])
    items   = relationship("OneOnOneItem", cascade="all, delete-orphan", order_by="OneOnOneItem.id",
                           back_populates="one_on_one")


class OneOnOneItem(Base):
    __tablename__ = "one_on_one_items"

    id            = Column(Integer, primary_key=True, index=True)
    one_on_one_id = Column(Integer, ForeignKey("one_on_ones.id", ondelete="CASCADE"), nullable=False, index=True)
    kind          = Column(String(10), nullable=False, default="agenda")
    text          = Column(String(300), nullable=False)
    owner_id      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)   # action items
    done          = Column(Boolean, nullable=False, default=False)
    done_at       = Column(DateTime, nullable=True)
    added_by      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    carried       = Column(Boolean, nullable=False, default=False)     # brought over from the last 1:1
    created_at    = Column(DateTime, default=datetime.utcnow, nullable=False)

    one_on_one = relationship("OneOnOne", back_populates="items")


class FeedbackRequest(Base):
    __tablename__ = "feedback_requests"

    id           = Column(Integer, primary_key=True, index=True)
    requester_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    asked_id     = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    objective_id = Column(Integer, ForeignKey("objectives.id", ondelete="SET NULL"), nullable=True)
    message      = Column(String(300), nullable=True)
    status       = Column(String(10), nullable=False, default="pending", index=True)
    feedback_id  = Column(Integer, nullable=True)         # the answer (no FK: feedback points back here)
    created_at   = Column(DateTime, default=datetime.utcnow, nullable=False)
    answered_at  = Column(DateTime, nullable=True)

    requester = relationship("Employee", foreign_keys=[requester_id])
    asked     = relationship("Employee", foreign_keys=[asked_id])


class Feedback(Base):
    __tablename__ = "feedback"

    id           = Column(Integer, primary_key=True, index=True)
    from_id      = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    to_id        = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    kind         = Column(String(12), nullable=False, default="praise", index=True)
    text         = Column(Text, nullable=False)
    value_tag    = Column(String(40), nullable=True)
    is_public    = Column(Boolean, nullable=False, default=False, index=True)
    objective_id = Column(Integer, ForeignKey("objectives.id", ondelete="SET NULL"), nullable=True)
    request_id   = Column(Integer, ForeignKey("feedback_requests.id", ondelete="SET NULL"), nullable=True)
    created_at   = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    sender   = relationship("Employee", foreign_keys=[from_id])
    receiver = relationship("Employee", foreign_keys=[to_id])
