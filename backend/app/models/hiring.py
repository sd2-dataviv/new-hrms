"""Phase 11 D: employee code series, one per legal entity.

A hire takes the next number under a row lock (SELECT ... FOR UPDATE), so two
hires at the same moment never get the same code and no number is skipped
unless a hire is rolled back after taking it (then the transaction gives the
number back with it). Existing codes are never changed.

    prefix "PN", with_year True, digits 4  ->  PN-2026-0001, PN-2026-0002, ...
    prefix "DXB", with_year False, digits 5 ->  DXB-00001
"""
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String

from app.core.database import Base


class EmployeeCodeSeries(Base):
    __tablename__ = "employee_code_series"

    id        = Column(Integer, primary_key=True, index=True)
    entity_id = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, unique=True)
    prefix    = Column(String(12), nullable=False)
    with_year = Column(Boolean, nullable=False, default=True)     # PN-2026-0001; the count restarts each year
    digits    = Column(Integer, nullable=False, default=4)
    year      = Column(Integer, nullable=True)                    # the year next_seq belongs to (with_year)
    next_seq  = Column(Integer, nullable=False, default=1)
    is_active = Column(Boolean, nullable=False, default=True)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
