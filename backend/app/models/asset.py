"""
Phase 14 C: assets register.

  AssetCategory   Laptop, Phone, Tool, Vehicle, Uniform set, ... with a tag prefix, a depreciation life
                  (years, straight-line) and owners (who manage this category besides HR)
  Asset           one thing the company owns: tag, serial, site, cost, warranty / AMC, status, condition,
                  the holder, and whether they acknowledged it
  AssetMovement   the history: added, assigned, acknowledged, returned, repair, retired, lost, ...

Status: in_stock → assigned → (returned) in_stock / in_repair / retired; lost.
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base

STATUSES = ("in_stock", "assigned", "in_repair", "retired", "lost")
CONDITIONS = ("new", "good", "fair", "damaged")


class AssetCategory(Base):
    __tablename__ = "asset_categories"

    id          = Column(Integer, primary_key=True, index=True)
    name        = Column(String(60), nullable=False, unique=True)
    prefix      = Column(String(8), nullable=False)
    life_years  = Column(Float, nullable=False, default=3.0)       # 0 = not depreciated
    owners      = Column(JSON, nullable=False, default=list)       # employee ids who manage this category
    sort        = Column(Integer, nullable=False, default=0)
    is_active   = Column(Boolean, nullable=False, default=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)


class Asset(Base):
    __tablename__ = "assets"
    __table_args__ = (UniqueConstraint("category_id", "serial", name="uq_asset_serial"),)

    id               = Column(Integer, primary_key=True, index=True)
    tag              = Column(String(30), nullable=False, unique=True)
    category_id      = Column(Integer, ForeignKey("asset_categories.id", ondelete="RESTRICT"), nullable=False, index=True)
    name             = Column(String(120), nullable=False)               # model / description
    serial           = Column(String(80), nullable=True)
    location_id      = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True, index=True)
    purchase_date    = Column(Date, nullable=True)
    cost             = Column(Float, nullable=True)
    currency         = Column(String(3), nullable=False, default="INR")
    supplier         = Column(String(120), nullable=True)
    invoice_no       = Column(String(60), nullable=True)
    warranty_end     = Column(Date, nullable=True)
    amc_end          = Column(Date, nullable=True)
    status           = Column(String(12), nullable=False, default="in_stock", index=True)
    condition        = Column(String(10), nullable=False, default="good")
    holder_id        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    assigned_at      = Column(DateTime, nullable=True)
    expected_return  = Column(Date, nullable=True)
    acknowledged_at  = Column(DateTime, nullable=True)
    exit_charge      = Column(Float, nullable=True)       # HR's amount for an exit charge (null: the book value)
    exit_charge_note = Column(String(200), nullable=True)
    notes            = Column(String(500), nullable=True)
    created_by       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at       = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at       = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    category  = relationship("AssetCategory")
    holder    = relationship("Employee", foreign_keys=[holder_id])
    movements = relationship("AssetMovement", back_populates="asset", cascade="all, delete-orphan",
                             order_by="AssetMovement.id")


class AssetMovement(Base):
    __tablename__ = "asset_movements"

    id          = Column(Integer, primary_key=True, index=True)
    asset_id    = Column(Integer, ForeignKey("assets.id", ondelete="CASCADE"), nullable=False, index=True)
    kind        = Column(String(16), nullable=False)    # added / assigned / acknowledged / returned / repair_out /
                                                        # repair_back / retired / lost / found / moved / charge / edited
    person_id   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)   # the holder involved
    by_id       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    condition   = Column(String(10), nullable=True)
    note        = Column(String(300), nullable=True)
    cost        = Column(Float, nullable=True)          # a repair's cost, a charge
    vendor      = Column(String(120), nullable=True)
    location_id = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)

    asset  = relationship("Asset", back_populates="movements")
    person = relationship("Employee", foreign_keys=[person_id])
    by     = relationship("Employee", foreign_keys=[by_id])
