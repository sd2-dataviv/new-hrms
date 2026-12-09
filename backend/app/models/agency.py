from datetime import datetime

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base


class Agency(Base):
    """A contractor agency that supplies staff (Phase 5 B). Its staff have
    employees.agency_id set; they get a contractor statement (no PF / ESI /
    TDS) and are paid by their pay_basis. default_shift_id: the shift its
    staff work when the roster has nothing for them."""
    __tablename__ = "agencies"

    id               = Column(Integer, primary_key=True, index=True)
    name             = Column(String(120), nullable=False, unique=True)
    contact_person   = Column(String(100), nullable=True)
    email            = Column(String(120), nullable=True)
    phone            = Column(String(30), nullable=True)
    gstin            = Column(String(15), nullable=True)
    default_shift_id = Column(Integer, ForeignKey("shifts.id", ondelete="SET NULL"), nullable=True)
    notes            = Column(Text, nullable=True)
    # Phase 6 B: the contractor's licence (Contract Labour Act), checked with the monthly challans
    licence_no       = Column(String(60), nullable=True)
    licence_expiry   = Column(Date, nullable=True)
    service_charge_pct = Column(Float, nullable=True)   # its fee on the wages (the bill check)
    # 36 A: the rest of the contract labour licence, and the agency's own PF / ESI codes
    licence_from        = Column(Date, nullable=True)
    licence_max_workers = Column(Integer, nullable=True)
    licence_state       = Column(String(40), nullable=True)
    licence_work        = Column(String(200), nullable=True)
    pf_code             = Column(String(30), nullable=True)
    esic_code           = Column(String(20), nullable=True)
    deposit_note        = Column(String(200), nullable=True)
    is_active        = Column(Boolean, nullable=False, default=True)
    created_at       = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at       = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    default_shift = relationship("Shift")
