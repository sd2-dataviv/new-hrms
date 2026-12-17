from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, Float, ForeignKey, Integer, String

from app.core.database import Base


class Location(Base):
    """An office/site and the timezone its attendance is kept in.

    Punch times are stored as the location's local wall-clock time, and the
    late / lunch / check-out rules are judged in that local time. Employees
    without a location belong to the default one (exactly one row has
    is_default), so a single-office setup needs no per-employee assignment.

    The geofence (services/geofence.py) is where a GPS punch must come from: a
    circle (latitude/longitude + radius_m) or, when `polygon` is set, that
    area. geofence_mode "off" ignores GPS, "lenient" records a punch from
    outside but flags it and tells the manager, "strict" refuses it.
    geofence_applies_to: which punches are checked ("in", "out" or "both").
    """
    __tablename__ = "locations"

    id         = Column(Integer, primary_key=True, index=True)
    name       = Column(String(100), nullable=False, unique=True)
    timezone   = Column(String(64), nullable=False)   # IANA name, e.g. "Asia/Kolkata"
    is_default = Column(Boolean, default=False, nullable=False)
    # The legal entity (company per country) this site belongs to (Phase 6 A)
    entity_id  = Column(Integer, ForeignKey("legal_entities.id", ondelete="RESTRICT"), nullable=True, index=True)
    state      = Column(String(40), nullable=True)   # Phase 6 B: the state / emirate (minimum wage, PT, LWF)
    is_active  = Column(Boolean, default=True, nullable=False)
    # 36 A: the principal employer's registration here, and which contract labour rules apply (osh / clra)
    pe_registration_no = Column(String(60), nullable=True)
    labour_rules       = Column(String(10), nullable=True)
    register_pack      = Column(String(20), nullable=True)   # 36 D: HR's pick; null = from the rules and state
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    # A factory's premises: the Factories Act rules (when the entity has them on) apply only here
    is_factory = Column(Boolean, default=False, nullable=False)

    latitude            = Column(Float, nullable=True)
    longitude           = Column(Float, nullable=True)
    radius_m            = Column(Integer, nullable=False, default=200)
    polygon             = Column(JSON, nullable=True)     # [[lat, lng], ...] (3+ points) or null
    geofence_mode       = Column(String(10), nullable=False, default="off")    # off / lenient / strict
    geofence_applies_to = Column(String(5), nullable=False, default="both")    # in / out / both
    # 45 C: how staff punch on the Punch page (face / button / both); the office network's addresses
    punch_method        = Column(String(10), nullable=False, default="face", server_default="face")
    office_ips          = Column(JSON, nullable=True)      # ["49.207.1.10", "10.0.0.0/24"] or null
