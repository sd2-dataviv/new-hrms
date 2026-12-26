"""
§74 (§66 phase 8): succession planning (restricted: the Succession area, ADR 0009).

  CriticalRole          a post that must not stay empty: company + job title + department (+ site), its holder or
                        vacant, why it matters, impact and risk of loss (HR's judgement). Retired, never deleted.
  Successor             a person on a role's slate: readiness (a person's decision, never computed), order,
                        development needs. A manager proposes, HR leadership accepts or declines.
  TalentReview          a session over some roles; the 9-box of a review cycle is shown as input only.
  TalentReviewDecision  one decision taken in a session (readiness, added, removed, risk, note), applied to the slate.

The holder column is holder_id (not employee_id), so org_scope does not hide a role; the service scopes roles.
"""
from datetime import datetime

from sqlalchemy import JSON, Column, Date, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import relationship

from app.core.database import Base

READINESS = ("ready_now", "1_2_years", "3_plus_years")
READINESS_LABELS = {"ready_now": "Ready Now", "1_2_years": "1-2 Years", "3_plus_years": "3+ Years"}
LEVELS = ("high", "medium", "low")                     # impact of loss, risk of loss
ROLE_STATUSES = ("active", "retired")
SUCCESSOR_STATUSES = ("proposed", "approved", "declined", "removed")
LIVE = ("proposed", "approved")
REVIEW_STATUSES = ("open", "closed")
DECISION_KINDS = ("readiness", "added", "removed", "risk", "note")


class CriticalRole(Base):
    __tablename__ = "critical_roles"

    id             = Column(Integer, primary_key=True, index=True)
    entity_id      = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    title          = Column(String(100), nullable=False)
    department_id  = Column(Integer, ForeignKey("departments.id", ondelete="SET NULL"), nullable=True, index=True)
    location_id    = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True)
    holder_id      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    why            = Column(String(500), nullable=True)
    impact         = Column(String(6), nullable=False, default="high")
    risk           = Column(String(6), nullable=False, default="medium")
    risk_note      = Column(String(300), nullable=True)
    owner_id       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    status         = Column(String(8), nullable=False, default="active", index=True)
    retired_reason = Column(String(300), nullable=True)
    reviewed_at    = Column(DateTime, nullable=True)              # the last talent review that decided on it
    created_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at     = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    holder = relationship("Employee", foreign_keys=[holder_id])
    successors = relationship("Successor", back_populates="role", cascade="all, delete-orphan",
                              order_by="Successor.sort, Successor.id")


class Successor(Base):
    __tablename__ = "successors"
    __table_args__ = (Index("uq_successor_live", "role_id", "employee_id", unique=True,
                            postgresql_where=text("status IN ('proposed', 'approved')"),
                            sqlite_where=text("status IN ('proposed', 'approved')")),)

    id             = Column(Integer, primary_key=True, index=True)
    role_id        = Column(Integer, ForeignKey("critical_roles.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id    = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    readiness      = Column(String(12), nullable=False)
    sort           = Column(Integer, nullable=False, default=0)
    development    = Column(String(1000), nullable=True)
    status         = Column(String(10), nullable=False, default="approved", index=True)
    proposed_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    proposed_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    decided_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at     = Column(DateTime, nullable=True)
    decision_note  = Column(String(500), nullable=True)
    removed_reason = Column(String(300), nullable=True)
    updated_at     = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    role = relationship("CriticalRole", back_populates="successors")
    employee = relationship("Employee", foreign_keys=[employee_id])


class TalentReview(Base):
    __tablename__ = "talent_reviews"

    id              = Column(Integer, primary_key=True, index=True)
    name            = Column(String(120), nullable=False)
    entity_id       = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True)
    department_ids  = Column(JSON, nullable=False, default=list)
    role_ids        = Column(JSON, nullable=False, default=list)
    review_cycle_id = Column(Integer, ForeignKey("review_cycles.id", ondelete="SET NULL"), nullable=True)
    held_on         = Column(Date, nullable=False)
    status          = Column(String(6), nullable=False, default="open", index=True)
    owner_id        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    notes           = Column(Text, nullable=True)
    created_by      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at      = Column(DateTime, nullable=False, default=datetime.utcnow)
    closed_by       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    closed_at       = Column(DateTime, nullable=True)

    decisions = relationship("TalentReviewDecision", back_populates="review", cascade="all, delete-orphan",
                             order_by="TalentReviewDecision.id")


class TalentReviewDecision(Base):
    __tablename__ = "talent_review_decisions"

    id           = Column(Integer, primary_key=True, index=True)
    review_id    = Column(Integer, ForeignKey("talent_reviews.id", ondelete="CASCADE"), nullable=False, index=True)
    role_id      = Column(Integer, ForeignKey("critical_roles.id", ondelete="CASCADE"), nullable=False, index=True)
    successor_id = Column(Integer, ForeignKey("successors.id", ondelete="SET NULL"), nullable=True)
    employee_id  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    kind         = Column(String(10), nullable=False)
    from_value   = Column(String(20), nullable=True)
    to_value     = Column(String(20), nullable=True)
    note         = Column(String(500), nullable=True)
    decided_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at   = Column(DateTime, nullable=False, default=datetime.utcnow)

    review = relationship("TalentReview", back_populates="decisions")


__all__ = ["CriticalRole", "Successor", "TalentReview", "TalentReviewDecision", "READINESS", "READINESS_LABELS",
           "LEVELS", "ROLE_STATUSES", "SUCCESSOR_STATUSES", "LIVE", "REVIEW_STATUSES", "DECISION_KINDS"]
