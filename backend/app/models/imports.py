"""
Phase 8 A: bulk imports. One row per upload that was imported (employees,
leave balances, loans, allowances, face photos): what it did, the rows it
refused, and, for new accounts, the one-time login sheet (sealed with
services/secretbox; wiped once downloaded).
"""
from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String, Text

from app.core.database import Base

IMPORT_KINDS = ("employees", "leave_balances", "loans", "allowances", "faces")


class ImportBatch(Base):
    __tablename__ = "import_batches"

    id              = Column(Integer, primary_key=True, index=True)
    kind            = Column(String(20), nullable=False)
    file_name       = Column(String(200), nullable=True)
    status          = Column(String(10), nullable=False, default="done")     # running / done / failed
    mode            = Column(String(20), nullable=True)                      # valid_only / all_or_nothing
    created_count   = Column(Integer, nullable=False, default=0)
    updated_count   = Column(Integer, nullable=False, default=0)
    skipped_count   = Column(Integer, nullable=False, default=0)
    errors          = Column(JSON, nullable=True)        # [{"row", "column", "message"}]
    results         = Column(JSON, nullable=True)        # faces: [{"code", "name", "status", "message"}]
    progress_done   = Column(Integer, nullable=True)
    progress_total  = Column(Integer, nullable=True)
    credentials     = Column(Text, nullable=True)        # sealed JSON [{code, name, login, password}]; null once taken
    credentials_downloaded_at = Column(DateTime, nullable=True)
    created_by      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    entity_id       = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at      = Column(DateTime, nullable=False, default=datetime.utcnow)
    finished_at     = Column(DateTime, nullable=True)
