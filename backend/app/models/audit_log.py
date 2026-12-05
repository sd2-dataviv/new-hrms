from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, JSON, String
from sqlalchemy.orm import relationship

from app.core.database import Base

# status values
STATUS_SUCCESS = "success"
STATUS_FAILURE = "failure"


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id           = Column(Integer, primary_key=True, index=True)
    performed_by = Column(Integer, ForeignKey("employees.id"), nullable=True)
    # Roadmap 20: done by a system root (performed_by is then null)
    system_user_id = Column(Integer, ForeignKey("system_users.id", ondelete="SET NULL"), nullable=True, index=True)
    action       = Column(String(100), nullable=False, index=True)
    details      = Column(JSON, nullable=True)
    timestamp    = Column(DateTime, default=datetime.utcnow, index=True)

     
    ip_address   = Column(String(45), nullable=True)    # 45 = max INET6_ADDRSTRLEN
    user_agent   = Column(String(400), nullable=True)

    
    status       = Column(String(20), default=STATUS_SUCCESS, nullable=False, index=True)

  
    resource_type = Column(String(50), nullable=True, index=True)
    resource_id   = Column(String(50), nullable=True)

    actor = relationship("Employee", foreign_keys=[performed_by])
