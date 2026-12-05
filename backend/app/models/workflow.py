"""
Phase 10 C: approvals that keep moving, and automations.

  ApprovalDelegation   "while I'm away, <delegate> decides for my team" (dates); the delegate
                       sees and decides what the manager could, never their own requests
  ApprovalReminder     which reminders / escalations were sent for a pending request (once each)
  AutomationRule       when <event> happens and <conditions> match, run <actions>
                       (a notification or a task to HR / the manager / the employee)
  AutomationRun        each time a rule ran, and what happened
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base


class ApprovalDelegation(Base):
    __tablename__ = "approval_delegations"

    id           = Column(Integer, primary_key=True, index=True)
    delegator_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    delegate_id  = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    start_date   = Column(Date, nullable=False)
    end_date     = Column(Date, nullable=False)
    note         = Column(String(200), nullable=True)
    created_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)
    revoked_at   = Column(DateTime, nullable=True)

    delegator = relationship("Employee", foreign_keys=[delegator_id])
    delegate  = relationship("Employee", foreign_keys=[delegate_id])


class ApprovalReminder(Base):
    __tablename__ = "approval_reminders"
    __table_args__ = (UniqueConstraint("kind", "item_id", "level", name="uq_approval_reminder"),)

    id      = Column(Integer, primary_key=True, index=True)
    kind    = Column(String(20), nullable=False)          # leave / overtime / correction
    item_id = Column(Integer, nullable=False)
    level   = Column(Integer, nullable=False)              # 1 reminder, 2 escalation
    sent_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class AutomationRule(Base):
    __tablename__ = "automation_rules"

    id          = Column(Integer, primary_key=True, index=True)
    name        = Column(String(120), nullable=False)
    event       = Column(String(40), nullable=False, index=True)
    conditions  = Column(JSON, nullable=False, default=list)   # [{"field", "op", "value"}]
    actions     = Column(JSON, nullable=False, default=list)   # [{"type": "notify" | "task", "to", "title", ...}]
    is_active   = Column(Boolean, nullable=False, default=True)
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    run_count   = Column(Integer, nullable=False, default=0)
    last_run_at = Column(DateTime, nullable=True)


class AutomationRun(Base):
    __tablename__ = "automation_runs"

    id         = Column(Integer, primary_key=True, index=True)
    rule_id    = Column(Integer, ForeignKey("automation_rules.id", ondelete="CASCADE"), nullable=False, index=True)
    event      = Column(String(40), nullable=False)
    ok         = Column(Boolean, nullable=False)
    detail     = Column(String(500), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
