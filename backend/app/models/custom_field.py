"""
Phase 10 B: fields HR adds without a code change (on employees for now). The values
live in employees.custom (JSON, {key: value}); this table says what each key is.
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, Integer, String, UniqueConstraint

from app.core.database import Base

FIELD_TYPES = ("text", "number", "date", "select", "boolean")
ENTITIES = ("employee", "probation_review")   # probation_review: Phase 12 check-in questions


class CustomField(Base):
    __tablename__ = "custom_fields"
    __table_args__ = (UniqueConstraint("entity", "key", name="uq_custom_field_key"),)

    id                = Column(Integer, primary_key=True, index=True)
    entity            = Column(String(20), nullable=False, default="employee")
    key               = Column(String(40), nullable=False)          # e.g. "blood_group"; fixed once made
    label             = Column(String(80), nullable=False)
    type              = Column(String(10), nullable=False)          # FIELD_TYPES; fixed once made
    options           = Column(JSON, nullable=True)                 # select: ["A+", "B+", ...]
    required          = Column(Boolean, nullable=False, default=False)
    help              = Column(String(200), nullable=True)
    sort              = Column(Integer, nullable=False, default=0)
    show_in_list      = Column(Boolean, nullable=False, default=False)
    employee_editable = Column(Boolean, nullable=False, default=False)   # the employee may set their own
    is_active         = Column(Boolean, nullable=False, default=True)
    created_at        = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at        = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
