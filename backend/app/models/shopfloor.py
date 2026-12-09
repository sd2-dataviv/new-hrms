"""
The shop floor (Phase 7 D).

  PieceRate         an operation's rate a piece; target a day and the incentive above it
  ProductionEntry   a worker's good / rejected pieces of one operation on one day
  ProductionLine    a line at a site: the headcount and the skills it needs (requirements)
  Skill / EmployeeSkill   the skills matrix: level 1-4, certificate valid until
  CanteenMeal       a meal taken; the month's meals are deducted with payroll
  PPEIssue          safety gear given, and when it is due for replacement
  SafetyIncident    an accident or a near miss at a site
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base

SKILL_LEVELS = {1: "Learning", 2: "With help", 3: "Independent", 4: "Can train others"}
MEALS = ("breakfast", "lunch", "dinner", "snack")
INCIDENT_KINDS = ("near_miss", "first_aid", "medical", "lost_time", "property")
INCIDENT_LABELS = {"near_miss": "Near miss", "first_aid": "First aid", "medical": "Medical treatment",
                   "lost_time": "Lost-time injury", "property": "Property damage"}


class PieceRate(Base):
    __tablename__ = "piece_rates"

    id             = Column(Integer, primary_key=True, index=True)
    code           = Column(String(30), nullable=False, unique=True)
    name           = Column(String(120), nullable=False)
    unit           = Column(String(20), nullable=False, default="piece")
    rate           = Column(Float, nullable=False)                 # a good piece (piece-rate pay)
    target_per_day = Column(Float, nullable=True)                  # incentive: above this a day
    incentive_rate = Column(Float, nullable=True)                  # a good piece above the target
    entity_id      = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True)
    is_active      = Column(Boolean, nullable=False, default=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)


class ProductionLine(Base):
    __tablename__ = "production_lines"

    id           = Column(Integer, primary_key=True, index=True)
    name         = Column(String(100), nullable=False)
    location_id  = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True, index=True)
    headcount    = Column(Integer, nullable=False, default=0)
    requirements = Column(JSON, nullable=False, default=list)      # [{"skill_id", "min_level", "count"}]
    is_active    = Column(Boolean, nullable=False, default=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)

    location = relationship("Location")


class ProductionEntry(Base):
    __tablename__ = "production_entries"
    __table_args__ = (UniqueConstraint("employee_id", "date", "piece_rate_id", name="uq_production_entry"),)

    id            = Column(Integer, primary_key=True, index=True)
    employee_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    date          = Column(Date, nullable=False, index=True)
    piece_rate_id = Column(Integer, ForeignKey("piece_rates.id", ondelete="RESTRICT"), nullable=False)
    quantity      = Column(Float, nullable=False, default=0)       # good pieces
    rejected      = Column(Float, nullable=False, default=0)
    rate          = Column(Float, nullable=True)                   # rates as entered: past pay stays
    target_per_day = Column(Float, nullable=True)
    incentive_rate = Column(Float, nullable=True)
    line_id       = Column(Integer, ForeignKey("production_lines.id", ondelete="SET NULL"), nullable=True)
    entered_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)

    piece_rate = relationship("PieceRate")
    employee   = relationship("Employee", foreign_keys=[employee_id])


class Skill(Base):
    __tablename__ = "skills"

    id                = Column(Integer, primary_key=True, index=True)
    name              = Column(String(100), nullable=False, unique=True)
    category          = Column(String(60), nullable=True)
    needs_certificate = Column(Boolean, nullable=False, default=False)   # e.g. forklift: expires
    is_active         = Column(Boolean, nullable=False, default=True)


class EmployeeSkill(Base):
    __tablename__ = "employee_skills"
    __table_args__ = (UniqueConstraint("employee_id", "skill_id", name="uq_employee_skill"),)

    id              = Column(Integer, primary_key=True, index=True)
    employee_id     = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    skill_id        = Column(Integer, ForeignKey("skills.id", ondelete="CASCADE"), nullable=False)
    level           = Column(Integer, nullable=False)              # SKILL_LEVELS
    certified_until = Column(Date, nullable=True)
    verified_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    updated_at      = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    skill = relationship("Skill")


class CanteenMeal(Base):
    __tablename__ = "canteen_meals"
    __table_args__ = (UniqueConstraint("employee_id", "date", "meal", name="uq_canteen_meal"),)

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    date        = Column(Date, nullable=False, index=True)
    meal        = Column(String(10), nullable=False)
    price       = Column(Float, nullable=False)                    # what the employee pays
    entered_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)


class PPEIssue(Base):
    __tablename__ = "ppe_issues"

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    item        = Column(String(60), nullable=False)               # helmet, safety shoes, gloves, ...
    size        = Column(String(20), nullable=True)
    quantity    = Column(Integer, nullable=False, default=1)
    issued_on   = Column(Date, nullable=False)
    replace_by  = Column(Date, nullable=True)
    notes       = Column(String(200), nullable=True)
    issued_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])


class SafetyIncident(Base):
    __tablename__ = "safety_incidents"

    id           = Column(Integer, primary_key=True, index=True)
    location_id  = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True, index=True)
    line_id      = Column(Integer, ForeignKey("production_lines.id", ondelete="SET NULL"), nullable=True)
    occurred_at  = Column(DateTime, nullable=False)                # site local time
    kind         = Column(String(12), nullable=False)
    description  = Column(Text, nullable=False)
    actions      = Column(Text, nullable=True)                     # what was done / will be done
    people       = Column(JSON, nullable=False, default=list)      # employee ids involved
    days_lost    = Column(Float, nullable=False, default=0)
    status       = Column(String(8), nullable=False, default="open")   # open / closed
    reported_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    closed_at    = Column(DateTime, nullable=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)

    location = relationship("Location")
