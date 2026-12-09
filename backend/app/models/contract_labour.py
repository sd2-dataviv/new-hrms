"""Roadmap 36 A-B: contract labour (OSH Code / CLRA).

  ContractWorkOrder   an agency's work at a site: dates, nature of work, headcount cap, core flag
  ContractWorker      a contract worker's register fields (one per employee with agency_id)
  ContractAlert       what the daily check found (licence ending, over the cap, after the order, threshold)

36 G: over_cap ("warn" / "refuse" new workers on a full order); alerts for an order ending in 30 / 7 days.
36 C: ContractWageCheck (a contractor's month at a site: the wage sheet, its findings, the paid proof and who
certified it) and ContractStatutoryFile (the contractor's ECR and ESI list for a month, parsed).
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base

LABOUR_RULES = ("osh", "clra")
OVER_CAP = ("warn", "refuse")
RELATIONS = ("father", "spouse", "mother", "guardian")
ALERT_KINDS = ("licence_ending", "licence_lapsed", "over_licence", "over_order", "after_order", "threshold",
               "core_no_reason", "no_order", "order_ending", "wage_check_due")
WAGE_SOURCES = ("attendance", "upload")
PROOF_KINDS = ("bank_file", "wage_register")
STATUTORY_KINDS = ("ecr", "esi")


class ContractWorkOrder(Base):
    __tablename__ = "contract_work_orders"

    id             = Column(Integer, primary_key=True, index=True)
    agency_id      = Column(Integer, ForeignKey("agencies.id", ondelete="CASCADE"), nullable=False, index=True)
    location_id    = Column(Integer, ForeignKey("locations.id", ondelete="RESTRICT"), nullable=False, index=True)
    number         = Column(String(40), nullable=False)
    nature_of_work = Column(String(200), nullable=False)
    starts_on      = Column(Date, nullable=False)
    ends_on        = Column(Date, nullable=True)
    max_workers    = Column(Integer, nullable=True)
    over_cap       = Column(String(10), nullable=False, default="warn", server_default="warn")
    core           = Column(Boolean, nullable=False, default=False)
    core_reason    = Column(Text, nullable=True)
    is_active      = Column(Boolean, nullable=False, default=True)
    created_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at     = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    agency   = relationship("Agency")
    location = relationship("Location")
    __table_args__ = (UniqueConstraint("agency_id", "number", name="uq_contract_order_number"),)


class ContractWorker(Base):
    __tablename__ = "contract_workers"

    id                = Column(Integer, primary_key=True, index=True)
    employee_id       = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, unique=True)
    work_order_id     = Column(Integer, ForeignKey("contract_work_orders.id", ondelete="SET NULL"), nullable=True,
                               index=True)
    relative_name     = Column(String(120), nullable=True)
    relation          = Column(String(10), nullable=True)
    aadhaar_last4     = Column(String(4), nullable=True)
    permanent_address = Column(Text, nullable=True)
    joined_site_on    = Column(Date, nullable=True)
    nature_of_work    = Column(String(200), nullable=True)
    left_site_on      = Column(Date, nullable=True)
    card_no           = Column(String(30), nullable=True, unique=True)
    certificate_no    = Column(String(30), nullable=True, unique=True)
    updated_by        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    updated_at        = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    employee   = relationship("Employee", foreign_keys=[employee_id])
    work_order = relationship("ContractWorkOrder")


class ContractAlert(Base):
    __tablename__ = "contract_alerts"

    id            = Column(Integer, primary_key=True, index=True)
    kind          = Column(String(20), nullable=False, index=True)
    ref           = Column(String(60), nullable=False)
    agency_id     = Column(Integer, ForeignKey("agencies.id", ondelete="CASCADE"), nullable=True, index=True)
    work_order_id = Column(Integer, ForeignKey("contract_work_orders.id", ondelete="CASCADE"), nullable=True)
    employee_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=True)
    on_day        = Column(Date, nullable=True)
    message       = Column(String(300), nullable=False)
    link          = Column(String(120), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    resolved_at   = Column(DateTime, nullable=True, index=True)

    __table_args__ = (UniqueConstraint("kind", "ref", name="uq_contract_alert"),)


class ContractWageCheck(Base):
    """rows: [{employee_id, code, name, grade, days, wages, ot_hours, ot_pay, deductions, net, rate, basis,
    findings: [{code, msg}]}]; summary: counts and the check-level findings."""
    __tablename__ = "contract_wage_checks"

    id             = Column(Integer, primary_key=True, index=True)
    agency_id      = Column(Integer, ForeignKey("agencies.id", ondelete="CASCADE"), nullable=False, index=True)
    location_id    = Column(Integer, ForeignKey("locations.id", ondelete="RESTRICT"), nullable=False, index=True)
    year           = Column(Integer, nullable=False)
    month          = Column(Integer, nullable=False)
    source         = Column(String(10), nullable=False, default="attendance")
    rows           = Column(JSON, nullable=False, default=list)
    summary        = Column(JSON, nullable=True)
    sheet_name     = Column(String(200), nullable=True)
    paid_on        = Column(Date, nullable=True)
    proof_kind     = Column(String(14), nullable=True)
    proof_name     = Column(String(200), nullable=True)
    proof_path     = Column(String(400), nullable=True)
    proof_by       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    proof_at       = Column(DateTime, nullable=True)
    certified_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    certified_name = Column(String(120), nullable=True)
    certified_role = Column(String(120), nullable=True)
    certified_at   = Column(DateTime, nullable=True)
    signature_path = Column(String(400), nullable=True)
    created_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at     = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    agency   = relationship("Agency")
    location = relationship("Location")
    __table_args__ = (UniqueConstraint("agency_id", "location_id", "year", "month", name="uq_contract_wage_check"),)


class ContractStatutoryFile(Base):
    """kind "ecr" (EPFO text file) or "esi" (the ESI list); rows: [{no, name, gross, wages, days}]."""
    __tablename__ = "contract_statutory_files"

    id          = Column(Integer, primary_key=True, index=True)
    agency_id   = Column(Integer, ForeignKey("agencies.id", ondelete="CASCADE"), nullable=False, index=True)
    year        = Column(Integer, nullable=False)
    month       = Column(Integer, nullable=False)
    kind        = Column(String(5), nullable=False)
    file_name   = Column(String(200), nullable=True)
    file_path   = Column(String(400), nullable=True)
    rows        = Column(JSON, nullable=False, default=list)
    errors      = Column(JSON, nullable=True)
    uploaded_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at  = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    agency = relationship("Agency")
    __table_args__ = (UniqueConstraint("agency_id", "year", "month", "kind", name="uq_contract_statutory_file"),)
