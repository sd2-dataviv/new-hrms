"""
§78 A: approval routes HR designs, and the flow a routed request keeps.

  ApprovalRoute   for one kind of request (leave / overtime / correction / expense), one company or every company
                  (entity_id null): conditions on the request's facts [{field, op, value}], 1-5 steps
                  [{name, who, people}], a priority (lower is checked first) and an on / off switch
  ApprovalFlow    one per routed request: the route's steps copied at submit (later edits never reach it), the
                  current step (1-based), the history [{step, name, by, by_name, as, action, note, at}] and
                  open / approved / rejected / cancelled; employee_id lets org_scope filter it like any other table
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, UniqueConstraint

from app.core.database import Base


class ApprovalRoute(Base):
    __tablename__ = "approval_routes"

    id         = Column(Integer, primary_key=True, index=True)
    kind       = Column(String(20), nullable=False, index=True)
    entity_id  = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=True, index=True)
    name       = Column(String(120), nullable=False)
    conditions = Column(JSON, nullable=False, default=list)
    steps      = Column(JSON, nullable=False, default=list)
    priority   = Column(Integer, nullable=False, default=100)
    active     = Column(Boolean, nullable=False, default=True)
    created_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, nullable=True)


class ApprovalFlow(Base):
    __tablename__ = "approval_flows"
    __table_args__ = (UniqueConstraint("kind", "item_id", name="uq_approval_flow"),)

    id          = Column(Integer, primary_key=True, index=True)
    kind        = Column(String(20), nullable=False)
    item_id     = Column(Integer, nullable=False)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    route_id    = Column(Integer, ForeignKey("approval_routes.id", ondelete="SET NULL"), nullable=True, index=True)
    route_name  = Column(String(120), nullable=False)
    steps       = Column(JSON, nullable=False, default=list)
    step        = Column(Integer, nullable=False, default=1)
    history     = Column(JSON, nullable=False, default=list)
    since       = Column(DateTime, nullable=False, default=datetime.utcnow)
    status      = Column(String(12), nullable=False, default="open", index=True)
