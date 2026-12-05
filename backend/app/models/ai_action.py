"""A change the AI Assistant wants to make, waiting for the person's Approve (AI-1, 2026-11-24)."""
from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String, Text

from app.core.database import Base


class AiPendingAction(Base):
    __tablename__ = "ai_pending_actions"

    id          = Column(String(32), primary_key=True)                 # random, in the approve link
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    tool        = Column(String(80), nullable=False)
    args        = Column(JSON, nullable=False, default=dict)
    summary     = Column(Text, nullable=True)                           # what the card shows
    state       = Column(JSON, nullable=False, default=dict)            # the conversation, to go on after
    status      = Column(String(12), nullable=False, default="pending") # pending / approved / declined / expired
    result      = Column(JSON, nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    expires_at  = Column(DateTime, nullable=False)
    decided_at  = Column(DateTime, nullable=True)
