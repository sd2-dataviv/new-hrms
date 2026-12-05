from datetime import datetime

from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base


class Holiday(Base):
    """A company holiday: everyone at the location (or every location when
    location_id is NULL) gets status "holiday" that day, with no per-employee
    attendance row needed."""
    __tablename__ = "holidays"

    id          = Column(Integer, primary_key=True, index=True)
    date        = Column(Date, nullable=False, index=True)
    name        = Column(String(100), nullable=False)
    location_id = Column(Integer, ForeignKey("locations.id"), nullable=True, index=True)  # NULL = all offices
    created_at  = Column(DateTime, default=datetime.utcnow, nullable=False)

    location = relationship("Location", foreign_keys=[location_id])
