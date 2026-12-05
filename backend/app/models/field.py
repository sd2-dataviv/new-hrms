"""
Roadmap 34 I1: field staff. Visits at customer places and the GPS trail while the app is open
(only on duty, only with the person's consent). Logic in services/field.py.

  FieldStaff     HR turns a person on; their consent (version, when, language) and any withdrawal
  FieldPlace     a customer or site: name, address, lat / lng and a radius (saved by HR or added on the spot)
  FieldVisit     start / end at a place with the location, an optional photo and a note
  LocationPoint  one trail point (UTC), deleted by the daily job after the company's keep days
35 C:
  FieldZone      a work area (a circle); a field person on duty outside theirs raises an alert
  FieldAlert     arrived / left a place, out of the area, no location, stopped long, fake location, tracking stopped
  FieldDay       km, points and no-location minutes per person per day (written by the 5-minute and nightly jobs)
"""
from datetime import datetime

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Index, Integer, String, UniqueConstraint

from app.core.database import Base


class FieldStaff(Base):
    __tablename__ = "field_staff"

    id              = Column(Integer, primary_key=True, index=True)
    employee_id     = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, unique=True)
    enabled         = Column(Boolean, nullable=False, default=True)
    vehicle         = Column(String(20), nullable=True)                    # car / two_wheeler (mileage)
    set_by          = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    set_at          = Column(DateTime, nullable=False, default=datetime.utcnow)
    consent_version = Column(Integer, nullable=True)
    consent_at      = Column(DateTime, nullable=True)
    consent_lang    = Column(String(5), nullable=True)
    consent_ip      = Column(String(45), nullable=True)
    withdrawn_at    = Column(DateTime, nullable=True)
    zone_id         = Column(Integer, ForeignKey("field_zones.id", ondelete="SET NULL"), nullable=True)   # 35 C
    track_key_hash  = Column(String(64), nullable=True, index=True)        # 35 C: the phone's tracking key (sha256)
    track_key_until = Column(DateTime, nullable=True)


class FieldPlace(Base):
    __tablename__ = "field_places"

    id         = Column(Integer, primary_key=True, index=True)
    entity_id  = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True, index=True)
    name       = Column(String(150), nullable=False)
    address    = Column(String(300), nullable=True)
    latitude   = Column(Float, nullable=False)
    longitude  = Column(Float, nullable=False)
    radius_m   = Column(Integer, nullable=False, default=150)
    source     = Column(String(10), nullable=False, default="hr")          # hr / spot
    is_active  = Column(Boolean, nullable=False, default=True)
    created_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class FieldVisit(Base):
    __tablename__ = "field_visits"

    id             = Column(Integer, primary_key=True, index=True)
    employee_id    = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    place_id       = Column(Integer, ForeignKey("field_places.id", ondelete="SET NULL"), nullable=True, index=True)
    place_name     = Column(String(150), nullable=False)
    day            = Column(Date, nullable=False, index=True)              # the person's local date
    status         = Column(String(12), nullable=False, default="open", index=True)   # open / done / not_ended
    started_at     = Column(DateTime, nullable=False)                      # UTC
    start_lat      = Column(Float, nullable=True)
    start_lng      = Column(Float, nullable=True)
    start_accuracy = Column(Float, nullable=True)
    distance_m     = Column(Float, nullable=True)                          # from the place at the start
    ended_at       = Column(DateTime, nullable=True)
    end_lat        = Column(Float, nullable=True)
    end_lng        = Column(Float, nullable=True)
    end_accuracy   = Column(Float, nullable=True)
    note           = Column(String(500), nullable=True)
    photo_stored   = Column(String(120), nullable=True)
    client_uuid    = Column(String(64), nullable=True, unique=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)


class LocationPoint(Base):
    __tablename__ = "location_points"
    __table_args__ = (Index("ix_location_points_employee_time", "employee_id", "captured_at"),)

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    captured_at = Column(DateTime, nullable=False, index=True)             # UTC, when the phone took it
    lat         = Column(Float, nullable=False)
    lng         = Column(Float, nullable=False)
    accuracy_m  = Column(Float, nullable=False)
    source      = Column(String(12), nullable=False, default="trail")      # trail / background / visit_start / visit_end
    mock        = Column(Boolean, nullable=True)                           # 35 C: the phone said fake location
    provider    = Column(String(8), nullable=True)                         # gps / network / web
    visit_id    = Column(Integer, ForeignKey("field_visits.id", ondelete="SET NULL"), nullable=True)
    client_uuid = Column(String(64), nullable=True, unique=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)


class FieldZone(Base):
    __tablename__ = "field_zones"

    id         = Column(Integer, primary_key=True, index=True)
    name       = Column(String(120), nullable=False)
    latitude   = Column(Float, nullable=False)
    longitude  = Column(Float, nullable=False)
    radius_m   = Column(Integer, nullable=False)
    entity_id  = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True)
    is_active  = Column(Boolean, nullable=False, default=True)
    created_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class FieldAlert(Base):
    __tablename__ = "field_alerts"
    __table_args__ = (Index("ix_field_alerts_emp_at", "employee_id", "at"),)

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False)
    kind        = Column(String(16), nullable=False, index=True)    # services/field_live.KINDS
    at          = Column(DateTime, nullable=False)                   # UTC
    ended_at    = Column(DateTime, nullable=True)                    # a stretch (out of area, no location...) ended
    place_id    = Column(Integer, ForeignKey("field_places.id", ondelete="SET NULL"), nullable=True)
    place_name  = Column(String(150), nullable=True)
    lat         = Column(Float, nullable=True)
    lng         = Column(Float, nullable=True)
    minutes     = Column(Integer, nullable=True)
    detail      = Column(String(300), nullable=True)
    seen_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    seen_at     = Column(DateTime, nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)


class FieldDay(Base):
    __tablename__ = "field_days"
    __table_args__ = (UniqueConstraint("employee_id", "day", name="uq_field_day"),)

    id              = Column(Integer, primary_key=True, index=True)
    employee_id     = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    day             = Column(Date, nullable=False, index=True)
    km              = Column(Float, nullable=False, default=0.0)
    points          = Column(Integer, nullable=False, default=0)
    first_at        = Column(DateTime, nullable=True)
    last_at         = Column(DateTime, nullable=True)
    no_location_min = Column(Integer, nullable=False, default=0)
    visits          = Column(Integer, nullable=False, default=0)
    alerts          = Column(Integer, nullable=False, default=0)
    mock_points     = Column(Integer, nullable=False, default=0)
    updated_at      = Column(DateTime, nullable=False, default=datetime.utcnow)
