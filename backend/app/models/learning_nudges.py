"""
§75 (§66 phase 9): learning nudges.

  LearningNudgeRule  when and how a course reminds: days before, on the day, overdue every N days (at most M), the
                     channels, escalations (after N overdue reminders: the manager, HR or a person), HR's note, the
                     send hour; one row is the default (none saved: the built-in Standard)
  LearningNudge      one message of a step to one person on one channel (sending, sent, failed, skipped, test, legacy);
                     unique per assignment, step, recipient and channel, so a step goes once; the token marks it opened
  LearningOptout     a person stopped the reminders of a non-mandatory course
  LearningRecHide    a person said "Not Interested" to a recommended course
  LearningLease      one run at a time (Run Now, the LMS sync) and its progress
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base

CHANNELS = ("app", "whatsapp", "email")
ESCALATE_TO = ("manager", "hr", "person")
NUDGE_STATUSES = ("sending", "sent", "failed", "skipped", "test", "legacy")


class LearningNudgeRule(Base):
    __tablename__ = "learning_nudge_rules"

    id            = Column(Integer, primary_key=True, index=True)
    name          = Column(String(80), nullable=False)
    before_days   = Column(JSON, nullable=False, default=list)        # [7, 3]: days before the due date
    on_due        = Column(Boolean, nullable=False, default=True)
    overdue_every = Column(Integer, nullable=False, default=7)        # 0: no overdue reminders
    overdue_max   = Column(Integer, nullable=True)                    # empty: while overdue
    channels      = Column(JSON, nullable=False, default=list)        # CHANNELS
    escalations   = Column(JSON, nullable=False, default=list)        # [{after, to, person_id, channels}]
    note          = Column(String(300), nullable=True)                # HR's line added to the message
    send_hour     = Column(Integer, nullable=False, default=9)        # in the person's site time
    is_default    = Column(Boolean, nullable=False, default=False)
    is_active     = Column(Boolean, nullable=False, default=True)
    created_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at    = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class LearningNudge(Base):
    __tablename__ = "learning_nudges"
    __table_args__ = (UniqueConstraint("assignment_id", "step", "recipient_id", "channel", name="uq_learning_nudge_step"),)

    id              = Column(Integer, primary_key=True, index=True)
    assignment_id   = Column(Integer, ForeignKey("course_assignments.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id     = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    course_id       = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    rule_id         = Column(Integer, ForeignKey("learning_nudge_rules.id", ondelete="SET NULL"), nullable=True)
    step            = Column(String(20), nullable=False)               # before:7 / due / overdue:2 / esc:0
    recipient_id    = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    channel         = Column(String(10), nullable=False)               # CHANNELS
    status          = Column(String(10), nullable=False, default="sending", index=True)
    reason          = Column(String(200), nullable=True)
    notification_id = Column(Integer, ForeignKey("notifications.id", ondelete="SET NULL"), nullable=True)
    message_log_id  = Column(Integer, ForeignKey("message_logs.id", ondelete="SET NULL"), nullable=True)
    token           = Column(String(32), nullable=True, unique=True)   # learner rows: the link's ?n=
    claimed_at      = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
    sent_at         = Column(DateTime, nullable=True)
    opened_at       = Column(DateTime, nullable=True)

    assignment = relationship("CourseAssignment")


class LearningOptout(Base):
    __tablename__ = "learning_optouts"
    __table_args__ = (UniqueConstraint("employee_id", "course_id", name="uq_learning_optout"),)

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    course_id   = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)


class LearningRecHide(Base):
    __tablename__ = "learning_rec_hides"
    __table_args__ = (UniqueConstraint("employee_id", "course_id", name="uq_learning_rec_hide"),)

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    course_id   = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)


class LearningLease(Base):
    __tablename__ = "learning_leases"

    name        = Column(String(20), primary_key=True)                # nudges_run / lms_sync
    holder      = Column(String(40), nullable=True)
    lease_until = Column(DateTime, nullable=True)
    state       = Column(JSON, nullable=False, default=dict)          # the last run: started, finished, counts, error
