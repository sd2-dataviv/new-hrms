"""
Roadmap 28 K: custom HR roles. Full Group HR builds one from the areas (None / View / Change) and the
switches; an HR user (role "admin") points to it through employees.hr_access_role_id (hr_role "custom").
"""
from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String

from app.core.database import Base


class HRAccessRole(Base):
    __tablename__ = "hr_access_roles"

    id          = Column(Integer, primary_key=True, index=True)
    name        = Column(String(80), nullable=False, unique=True)
    description = Column(String(300), nullable=True)
    areas       = Column(JSON, nullable=False, default=dict)      # {area: "view" | "change"}; missing = none
    switches    = Column(JSON, nullable=False, default=dict)      # {approve, download, sens_pay, ...: bool}
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    updated_at  = Column(DateTime, nullable=True)
