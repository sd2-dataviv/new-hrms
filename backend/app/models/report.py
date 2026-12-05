from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, LargeBinary, String, Text, Time
from sqlalchemy.orm import relationship

from app.core.database import Base

REPORT_FREQUENCIES = ("daily", "weekly", "monthly")
REPORT_SCOPES = ("all", "location", "department", "agency")


class ReportSchedule(Base):
    """A timesheet report e-mailed on a schedule (Phase 5 C), as an Excel file.

    daily   yesterday, sent every day at send_time
    weekly  last Monday-Sunday, sent on Mondays
    monthly last month, sent on the 1st
    scope: everyone, one site (scope_id), one department (scope_value) or one
    agency (scope_id)."""
    __tablename__ = "report_schedules"

    id          = Column(Integer, primary_key=True, index=True)
    name        = Column(String(100), nullable=False)
    frequency   = Column(String(10), nullable=False)
    send_time   = Column(Time, nullable=False)                 # office (IST) time
    recipients  = Column(JSON, nullable=False, default=list)   # e-mail addresses
    scope       = Column(String(12), nullable=False, default="all")
    scope_id    = Column(Integer, nullable=True)
    scope_value = Column(String(100), nullable=True)
    is_active   = Column(Boolean, nullable=False, default=True)
    last_run_on = Column(Date, nullable=True)                  # the day it last ran (once a day at most)
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)


class ReportRun(Base):
    """One report made: by a schedule or "Send now", kept with its file so it
    can be downloaded again. status: emailed / not_emailed (no SMTP settings or
    no recipients) / failed."""
    __tablename__ = "report_runs"

    id          = Column(Integer, primary_key=True, index=True)
    schedule_id = Column(Integer, ForeignKey("report_schedules.id", ondelete="SET NULL"), nullable=True, index=True)
    name        = Column(String(100), nullable=False)
    start       = Column(Date, nullable=False)
    end         = Column(Date, nullable=False)
    scope_label = Column(String(150), nullable=False)
    recipients  = Column(JSON, nullable=False, default=list)
    status      = Column(String(12), nullable=False)
    error       = Column(Text, nullable=True)
    filename    = Column(String(150), nullable=False)
    content     = Column(LargeBinary, nullable=False)
    size        = Column(Integer, nullable=False)
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)

    schedule = relationship("ReportSchedule")
