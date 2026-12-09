from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base


class Department(Base):
    """An organisational unit.

    `parent_id` allows nesting (Engineering > Platform), which is what a real
    org chart needs. Kept to a simple adjacency list rather than nested sets:
    department trees are shallow and rarely reshaped, so the cost of a
    recursive read is irrelevant next to the complexity of the alternative.
    """

    __tablename__ = "departments"

    id          = Column(Integer, primary_key=True, index=True)
    name        = Column(String(100), nullable=False, unique=True, index=True)
    code        = Column(String(20), nullable=True, unique=True)
    description = Column(Text, nullable=True)

    # The department head. Nullable — a department can exist between heads.
    head_id   = Column(Integer, ForeignKey("employees.id"), nullable=True)
    parent_id = Column(Integer, ForeignKey("departments.id"), nullable=True, index=True)

    is_active  = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    head     = relationship("Employee", foreign_keys=[head_id])
    parent   = relationship("Department", remote_side=[id], backref="children")
    teams    = relationship("Team", back_populates="department")


class Team(Base):
    """A team inside a department.

    Separate from Department rather than another level of the same tree because
    a team has a lead and a department has a head, and conflating the two makes
    "who approves this" ambiguous.
    """

    __tablename__ = "teams"

    id            = Column(Integer, primary_key=True, index=True)
    name          = Column(String(100), nullable=False, index=True)
    description   = Column(Text, nullable=True)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=False, index=True)
    lead_id       = Column(Integer, ForeignKey("employees.id"), nullable=True)

    is_active  = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    department = relationship("Department", back_populates="teams")
    lead       = relationship("Employee", foreign_keys=[lead_id])
