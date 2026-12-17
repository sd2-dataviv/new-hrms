"""48 A5: a company's authorised signatories, the people who may sign its letters."""
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base


class AuthorisedSignatory(Base):
    """person_id, not employee_id: a group director outside an HR's companies may sign for one of them."""
    __tablename__ = "authorised_signatories"

    id          = Column(Integer, primary_key=True, index=True)
    entity_id   = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    person_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    designation = Column(String(100), nullable=False)                  # as printed on the letter
    authority   = Column(String(200), nullable=False)                  # e.g. "Board resolution 12 of 1 Apr 2026"
    is_active   = Column(Boolean, nullable=False, default=True)
    added_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    removed_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    removed_at  = Column(DateTime, nullable=True)

    person = relationship("Employee", foreign_keys=[person_id])
