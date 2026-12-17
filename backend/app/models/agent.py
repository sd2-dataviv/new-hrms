"""47 B: what the AI agents ran and what they found (the Agent Inbox)."""
from datetime import datetime

from sqlalchemy import JSON, Column, Date, DateTime, ForeignKey, Integer, String, Text

from app.core.database import Base

ITEM_STATUSES = ("suggested", "pending_approval", "approving", "done", "dismissed", "failed", "expired")
OPEN_STATUSES = ("suggested", "pending_approval")


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id         = Column(Integer, primary_key=True, index=True)
    agent      = Column(String(40), nullable=False, index=True)
    trigger    = Column(String(10), nullable=False, default="schedule")        # schedule / manual / event
    status     = Column(String(8), nullable=False, default="running")          # running / done / failed
    started_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    started_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
    ended_at   = Column(DateTime, nullable=True)
    summary    = Column(String(300), nullable=True)
    items      = Column(Integer, nullable=False, default=0)
    error      = Column(String(300), nullable=True)


class AgentItem(Base):
    __tablename__ = "agent_items"

    id          = Column(Integer, primary_key=True, index=True)
    run_id      = Column(Integer, ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    agent       = Column(String(40), nullable=False, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=True, index=True)
    day         = Column(Date, nullable=True)
    title       = Column(String(200), nullable=False)
    detail      = Column(Text, nullable=True)
    evidence    = Column(JSON, nullable=True)                                   # what it looked at: [{label, value}]
    action      = Column(String(40), nullable=True)                             # a registered action (services/agent_runtime)
    params      = Column(JSON, nullable=True)
    level       = Column(Integer, nullable=False, default=0)                    # the autonomy level it was made at
    status      = Column(String(16), nullable=False, default="suggested", index=True)
    dedupe_key  = Column(String(100), nullable=True, index=True)
    decided_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at  = Column(DateTime, nullable=True)
    result      = Column(String(300), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
