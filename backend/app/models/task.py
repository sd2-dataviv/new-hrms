from datetime import datetime

from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base

TASK_STATUSES   = ("pending", "in_progress", "completed", "cancelled")
TASK_PRIORITIES = ("low", "medium", "high", "urgent")

# Statuses an assignee may set on their own task. Cancelling is an
# administrative decision, so it is deliberately absent.
ASSIGNEE_SETTABLE = ("pending", "in_progress", "completed")


class Task(Base):
    __tablename__ = "tasks"

    id          = Column(Integer, primary_key=True, index=True)

    # Who must do it. Indexed because the common query is "my tasks".
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False, index=True)
    # Who handed it out — always an admin.
    assigned_by = Column(Integer, ForeignKey("employees.id"), nullable=True)

    title       = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    status      = Column(String(20), default="pending", nullable=False, index=True)
    priority    = Column(String(20), default="medium", nullable=False)
    due_date    = Column(Date, nullable=True)

    created_at   = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at   = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)

    assignee = relationship("Employee", foreign_keys=[employee_id])
    assigner = relationship("Employee", foreign_keys=[assigned_by])

    @property
    def is_overdue(self) -> bool:
        if self.due_date is None or self.status in ("completed", "cancelled"):
            return False
        return self.due_date < datetime.utcnow().date()
