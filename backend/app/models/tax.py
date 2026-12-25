"""
Phase 14 E: India income tax declarations.

  TaxDeclaration  one per person per financial year ("2026-27"): the regime (new / old), what they
                  invest or pay (80C, 80D, NPS, home-loan interest), the rent they pay (HRA), and the
                  previous employer's salary and TDS for someone who joined mid-year. TDS in payroll
                  uses it; after the proof window only what HR accepted from the proofs counts.
  TaxProof        a receipt / certificate for one item; HR accepts an amount (all or part) or rejects it.
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.core.fieldcrypt import SealedJSON

# what can be declared (old regime only, except the previous employer's salary)
ITEMS = ("80c_ppf", "80c_elss", "80c_lic", "80c_tuition", "80c_home_principal", "80c_nsc", "80c_other",
         "80d_self", "80d_parents", "80ccd1b", "24b", "rent", "prev_employer")
PROOF_STATUSES = ("pending", "accepted", "rejected")


class TaxDeclaration(Base):
    __tablename__ = "tax_declarations"
    __table_args__ = (UniqueConstraint("employee_id", "fy", name="uq_tax_declaration"),)

    id              = Column(Integer, primary_key=True, index=True)
    employee_id     = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    fy              = Column(String(7), nullable=False)                    # "2026-27"
    regime          = Column(String(3), nullable=False, default="new")     # new / old
    regime_unlocked = Column(Boolean, nullable=False, default=False)       # HR let them change it after the lock
    items           = Column(JSON, nullable=False, default=dict)          # {"80c_ppf": 50000, ...}
    senior_self     = Column(Boolean, nullable=False, default=False)       # 80D: 60 or over
    senior_parents  = Column(Boolean, nullable=False, default=False)
    rent            = Column(SealedJSON, nullable=True)  # {monthly, months, metro, landlord_name, landlord_pan, address}
    prev_employer   = Column(JSON, nullable=True)       # {name, tan, income, tds, pf, pt}
    status          = Column(String(10), nullable=False, default="draft")  # draft / submitted
    submitted_at    = Column(DateTime, nullable=True)
    created_at      = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at      = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])
    proofs   = relationship("TaxProof", back_populates="declaration", cascade="all, delete-orphan",
                            order_by="TaxProof.id")


class TaxProof(Base):
    __tablename__ = "tax_proofs"

    id              = Column(Integer, primary_key=True, index=True)
    declaration_id  = Column(Integer, ForeignKey("tax_declarations.id", ondelete="CASCADE"), nullable=False, index=True)
    item            = Column(String(20), nullable=False)
    amount          = Column(Float, nullable=False)                        # what this proof shows
    status          = Column(String(10), nullable=False, default="pending")
    accepted_amount = Column(Float, nullable=True)
    note            = Column(String(300), nullable=True)                   # HR: why part / none was accepted
    reviewed_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    reviewed_at     = Column(DateTime, nullable=True)
    stored          = Column(String(120), nullable=False)
    name            = Column(String(120), nullable=True)
    content_type    = Column(String(40), nullable=True)
    size            = Column(Integer, nullable=True)
    sha256          = Column(String(64), nullable=True)
    created_at      = Column(DateTime, nullable=False, default=datetime.utcnow)

    declaration = relationship("TaxDeclaration", back_populates="proofs")
