"""
Roadmap 26 D: salary structures (templates) and who is on which, from which month.

  SalaryStructure    a template of lines (India): basic, DA, HRA, special (the balance), employer PF / ESI,
                     gratuity, ... (components JSON, checked by services/salary_structure.clean_components)
  EmployeeStructure  a person's template from a payroll month on (null structure = back to today's rule),
                     with their own fixed amounts for some lines (overrides)

For someone on a structure, employees.monthly_salary is the monthly GROSS (it stays the one dated pay
figure that job changes, revisions and arrears move); the template splits it into lines and the CTC
follows from it. Without a structure, monthly_salary is the basic as before (Basic + 40 % HRA).
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base


class SalaryStructure(Base):
    __tablename__ = "salary_structures"

    id          = Column(Integer, primary_key=True, index=True)
    name        = Column(String(80), nullable=False)
    entity_id   = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True, index=True)
    description = Column(String(300), nullable=True)
    components  = Column(JSON, nullable=False, default=list)
    is_active   = Column(Boolean, nullable=False, default=True)
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at  = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class EmployeeStructure(Base):
    __tablename__ = "employee_salary_structures"
    __table_args__ = (UniqueConstraint("employee_id", "from_year", "from_month", name="uq_employee_structure_month"),)

    id           = Column(Integer, primary_key=True, index=True)
    employee_id  = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    structure_id = Column(Integer, ForeignKey("salary_structures.id", ondelete="SET NULL"), nullable=True)
    from_year    = Column(Integer, nullable=False)
    from_month   = Column(Integer, nullable=False)
    overrides    = Column(JSON, nullable=False, default=dict)       # {code: monthly amount}
    note         = Column(String(300), nullable=True)
    created_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)

    structure = relationship("SalaryStructure")
