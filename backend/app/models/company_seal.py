"""Roadmap 28 O: a company's document seal (its certificate, the key sealed with secretbox)."""
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text

from app.core.database import Base


class CompanySeal(Base):
    __tablename__ = "company_seals"

    id          = Column(Integer, primary_key=True, index=True)
    entity_id   = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=True, index=True)
    source      = Column(String(10), nullable=False, default="generated")      # generated / uploaded
    cert_pem    = Column(Text, nullable=False)
    chain_pem   = Column(Text, nullable=True)
    key_sealed  = Column(Text, nullable=False)
    subject     = Column(String(200), nullable=True)
    valid_to    = Column(DateTime, nullable=True)
    is_active   = Column(Boolean, nullable=False, default=True)
    uploaded_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
