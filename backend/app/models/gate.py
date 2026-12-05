"""
Roadmap 33: the factory gate.

  GatePass       an employee going out during the shift: asked, approved by their manager, out / in at the gate
  Visitor        someone visiting: registered at the gate (or invited by the host), host allows, in / out
  MaterialPass   goods going out (returnable or not): approved, checked out, items back
Employee.gate_location_id: the site where this person keeps the gate (the guard).
"""
from datetime import datetime

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Time
from sqlalchemy.orm import relationship

from app.core.database import Base

GATE_KINDS = ("personal", "official", "medical")
GATE_STATUSES = ("pending", "approved", "rejected", "cancelled", "out", "back", "not_back")
VISITOR_STATUSES = ("expected", "waiting", "allowed", "declined", "in", "out", "cancelled")
MATERIAL_KINDS = ("returnable", "non_returnable")
MATERIAL_STATUSES = ("pending", "approved", "rejected", "cancelled", "out", "part_back", "back")


class GatePass(Base):
    __tablename__ = "gate_passes"

    id             = Column(Integer, primary_key=True, index=True)
    employee_id    = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    location_id    = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True, index=True)
    day            = Column(Date, nullable=False, index=True)              # the site's local date
    kind           = Column(String(10), nullable=False)
    reason         = Column(String(300), nullable=True)
    out_time       = Column(Time, nullable=False)                          # planned, local
    back_time      = Column(Time, nullable=False)
    status         = Column(String(10), nullable=False, default="pending", index=True)
    source         = Column(String(10), nullable=False, default="app")     # app / whatsapp
    approver_id    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at     = Column(DateTime, nullable=True)
    note           = Column(String(300), nullable=True)
    out_at         = Column(DateTime, nullable=True)                       # UTC, at the gate
    out_by         = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    in_at          = Column(DateTime, nullable=True)
    in_by          = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    minutes        = Column(Integer, nullable=True)                        # actually out
    over_allowance = Column(Boolean, nullable=False, default=False)        # personal time past the short-leave hours
    warned_at      = Column(DateTime, nullable=True)                       # "not back" told to the manager
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at     = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])
    approver = relationship("Employee", foreign_keys=[approver_id])
    location = relationship("Location")


class Visitor(Base):
    __tablename__ = "visitors"

    id           = Column(Integer, primary_key=True, index=True)
    location_id  = Column(Integer, ForeignKey("locations.id", ondelete="CASCADE"), nullable=False, index=True)
    name         = Column(String(100), nullable=False)
    phone        = Column(String(20), nullable=True)
    company      = Column(String(120), nullable=True)
    purpose      = Column(String(200), nullable=True)
    host_id      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    people       = Column(Integer, nullable=False, default=1)
    id_kind      = Column(String(20), nullable=True)
    id_last4     = Column(String(4), nullable=True)
    vehicle      = Column(String(20), nullable=True)
    photo_stored = Column(String(120), nullable=True)
    badge        = Column(String(20), nullable=True)
    status       = Column(String(10), nullable=False, default="waiting", index=True)
    expected_on  = Column(Date, nullable=True, index=True)                 # invited by the host
    code_hash    = Column(String(64), nullable=True, index=True)
    safety_ok    = Column(Boolean, nullable=False, default=False)
    host_note    = Column(String(200), nullable=True)
    decided_at   = Column(DateTime, nullable=True)
    decided_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    in_at        = Column(DateTime, nullable=True)
    in_by        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    out_at       = Column(DateTime, nullable=True)
    out_by       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
    updated_at   = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    blanked_at   = Column(DateTime, nullable=True)                         # personal details removed

    host = relationship("Employee", foreign_keys=[host_id])
    location = relationship("Location")


class MaterialPass(Base):
    __tablename__ = "material_passes"

    id            = Column(Integer, primary_key=True, index=True)
    number        = Column(String(20), nullable=False, unique=True)
    location_id   = Column(Integer, ForeignKey("locations.id", ondelete="CASCADE"), nullable=False, index=True)
    kind          = Column(String(14), nullable=False)
    purpose       = Column(String(300), nullable=False)
    party         = Column(String(150), nullable=True)                     # sent to
    carrier       = Column(String(100), nullable=True)
    vehicle       = Column(String(20), nullable=True)
    expected_back = Column(Date, nullable=True)
    status        = Column(String(10), nullable=False, default="pending", index=True)
    requested_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    approver_id   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at    = Column(DateTime, nullable=True)
    note          = Column(String(300), nullable=True)
    out_at        = Column(DateTime, nullable=True)
    out_by        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    closed_at     = Column(DateTime, nullable=True)
    warned_at     = Column(DateTime, nullable=True)                        # overdue told
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at    = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    items = relationship("MaterialItem", back_populates="material_pass", cascade="all, delete-orphan",
                         order_by="MaterialItem.id")
    requester = relationship("Employee", foreign_keys=[requested_by])
    location = relationship("Location")


class MaterialItem(Base):
    __tablename__ = "material_items"

    id          = Column(Integer, primary_key=True, index=True)
    pass_id     = Column(Integer, ForeignKey("material_passes.id", ondelete="CASCADE"), nullable=False, index=True)
    description = Column(String(200), nullable=False)
    qty         = Column(Float, nullable=False, default=1)
    unit        = Column(String(12), nullable=False, default="nos")
    asset_id    = Column(Integer, ForeignKey("assets.id", ondelete="SET NULL"), nullable=True)
    back_qty    = Column(Float, nullable=False, default=0)
    back_at     = Column(DateTime, nullable=True)

    material_pass = relationship("MaterialPass", back_populates="items")
