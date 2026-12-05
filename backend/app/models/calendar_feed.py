"""Roadmap 28 P: a person's calendar feed link (only the token's hash is kept)."""
from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String

from app.core.database import Base


class CalendarFeed(Base):
    __tablename__ = "calendar_feeds"

    id           = Column(Integer, primary_key=True, index=True)
    employee_id  = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    kind         = Column(String(10), nullable=False)               # mine / team / holidays
    token_sha256 = Column(String(64), nullable=False, unique=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)
    last_used_at = Column(DateTime, nullable=True)
    revoked_at   = Column(DateTime, nullable=True)
