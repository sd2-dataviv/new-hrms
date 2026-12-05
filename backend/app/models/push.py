"""34 E1: a phone or browser that gets web push notifications (one row a device)."""
from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String

from app.core.database import Base


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    endpoint    = Column(String(1000), nullable=False, unique=True)
    p256dh      = Column(String(200), nullable=False)
    auth        = Column(String(100), nullable=False)
    user_agent  = Column(String(300), nullable=True)
    created_at  = Column(DateTime, default=datetime.utcnow, nullable=False)
    last_ok_at  = Column(DateTime, nullable=True)
    failures    = Column(Integer, default=0, nullable=False)
