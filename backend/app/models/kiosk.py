from datetime import datetime

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base


class KioskDevice(Base):
    """A shared tablet at a site that recognises whoever stands in front of it.

    HR adds it (name + site) and gets a 6-digit pairing code, good once for
    10 minutes. The tablet trades the code for a long-lived device token. Only
    SHA-256 hashes of the code and the token are stored. A kiosk is a device,
    not a person: its token opens the /api/kiosk/* endpoints and nothing else.
    revoked_at set = the token no longer works (pair again for a new one).
    """
    __tablename__ = "kiosk_devices"

    id               = Column(Integer, primary_key=True, index=True)
    name             = Column(String(60), nullable=False)
    location_id      = Column(Integer, ForeignKey("locations.id", ondelete="CASCADE"), nullable=False)
    token_hash       = Column(String(64), nullable=True, unique=True)
    pair_code_hash   = Column(String(64), nullable=True)
    pair_expires_at  = Column(DateTime, nullable=True)     # UTC
    paired_at        = Column(DateTime, nullable=True)
    last_seen_at     = Column(DateTime, nullable=True)
    last_lat         = Column(Float, nullable=True)
    last_lng         = Column(Float, nullable=True)
    revoked_at       = Column(DateTime, nullable=True)
    created_by       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at       = Column(DateTime, nullable=False, default=datetime.utcnow)

    location = relationship("Location")
