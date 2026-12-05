"""
Roadmap 28 Q: salary benchmarking: the market figures the client has (a survey's sheet, or HR's own), never
fetched from the web.

  MarketSource  a file: its name, date, currency, basis (monthly fixed pay / yearly CTC), ageing % a year
  MarketRate    a survey job's percentiles (P10-P90) for a level and region
  MarketMap     a survey job -> our designation (and grade); kept for next year's file
  RegionMap     a survey region -> our sites
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String

from app.core.database import Base


class MarketSource(Base):
    __tablename__ = "market_sources"

    id          = Column(Integer, primary_key=True, index=True)
    name        = Column(String(150), nullable=False)
    as_of       = Column(Date, nullable=False)
    currency    = Column(String(3), nullable=False, default="INR")
    basis       = Column(String(10), nullable=False, default="monthly")      # monthly / ctc_year
    ageing_pct  = Column(Float, nullable=True)                                # None: the company setting
    file_name   = Column(String(200), nullable=True)
    is_active   = Column(Boolean, nullable=False, default=True)
    uploaded_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    uploaded_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MarketRate(Base):
    __tablename__ = "market_rates"

    id        = Column(Integer, primary_key=True, index=True)
    source_id = Column(Integer, ForeignKey("market_sources.id", ondelete="CASCADE"), nullable=False, index=True)
    job_key   = Column(String(160), nullable=False, index=True)              # the code, else the title (lower case)
    job_code  = Column(String(60), nullable=True)
    job_title = Column(String(150), nullable=True)
    level     = Column(String(60), nullable=True)
    region    = Column(String(80), nullable=True)
    p10       = Column(Float, nullable=True)
    p25       = Column(Float, nullable=True)
    p50       = Column(Float, nullable=False)
    p75       = Column(Float, nullable=True)
    p90       = Column(Float, nullable=True)


class MarketMap(Base):
    __tablename__ = "market_maps"

    id          = Column(Integer, primary_key=True, index=True)
    job_key     = Column(String(160), nullable=False, index=True)
    designation = Column(String(100), nullable=False)
    grade_id    = Column(Integer, ForeignKey("pay_grades.id", ondelete="SET NULL"), nullable=True)
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)


class RegionMap(Base):
    __tablename__ = "market_region_maps"

    id           = Column(Integer, primary_key=True, index=True)
    region       = Column(String(80), nullable=False)
    location_ids = Column(JSON, nullable=False, default=list)
