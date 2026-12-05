from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base

# Drives the icon/colour in the UI and lets employees filter their feed.
NOTIFICATION_CATEGORIES = ("general", "leave", "task", "document", "payroll", "announcement", "attendance",
                           "approval", "automation")   # Phase 10 C


class Notification(Base):
    __tablename__ = "notifications"

    id          = Column(Integer, primary_key=True, index=True)

    # The recipient. Every read path filters on this — a notification belongs
    # to exactly one employee, so there is no shared-row ambiguity to get wrong.
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False, index=True)

    title    = Column(String(200), nullable=False)
    message  = Column(Text, nullable=True)
    category = Column(String(30), default="general", nullable=False, index=True)

    # Optional in-app destination, e.g. "/leaves" — kept as a relative path so
    # it can never be used to bounce a user off-site.
    link = Column(String(200), nullable=True)

    is_read    = Column(Boolean, default=False, nullable=False, index=True)
    read_at    = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    # Who triggered it; null for system-generated entries.
    created_by = Column(Integer, ForeignKey("employees.id"), nullable=True)

    employee = relationship("Employee", foreign_keys=[employee_id])
