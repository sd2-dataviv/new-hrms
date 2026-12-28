"""
§78 C (ADR 0018): a sensitive case open only to named HR people.

  CaseRestriction  one per restricted case (a discipline case, a grievance ticket, a confidential exit): the HR
                   people who still see it and why. Lifted = the row deleted; the audit log keeps the history.
"""
from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String, UniqueConstraint

from app.core.database import Base

KINDS = ("discipline", "grievance", "exit")


class CaseRestriction(Base):
    __tablename__ = "case_restrictions"
    __table_args__ = (UniqueConstraint("kind", "case_id", name="uq_case_restriction"),)

    id         = Column(Integer, primary_key=True, index=True)
    kind       = Column(String(12), nullable=False)                 # discipline / grievance / exit
    case_id    = Column(Integer, nullable=False)                    # discipline_cases / help_tickets / exit_cases id
    people     = Column(JSON, nullable=False, default=list)         # employee ids who still see it
    reason     = Column(String(500), nullable=False)
    created_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
