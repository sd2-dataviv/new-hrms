"""
Phase 17 D: the report builder.

  SavedReport       a report HR built: a definition (dataset, fields, filters, group-by, aggregates, sort,
                    limit; checked against the code catalogue in services/report_builder.py when saved and on
                    every run), who it is shared with (employee ids and/or every HR user) and an optional
                    e-mail schedule (daily / weekly / monthly at a time, to a list of addresses).
  ReportBuilderRun  every run that leaves the screen: an export (Excel / CSV), a saved report opened, a
                    scheduled send. A scheduled run keeps its file so it can be downloaded when it was
                    not e-mailed (no SMTP, no recipients).

Neither table has an `employee_id` column on purpose: org_scope would filter it by the HR's entities, and
a report or its log belongs to its owner, not to an employee record. The rows a run shows are scoped by the
viewer when it runs.
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint

from app.core.database import Base

SCHEDULE_FREQUENCIES = ("none", "daily", "weekly", "monthly")
RUN_FORMATS = ("view", "xlsx", "csv", "pdf")
RUN_STATUSES = ("ok", "emailed", "not_emailed", "failed")


class SavedReport(Base):
    __tablename__ = "saved_reports"

    id               = Column(Integer, primary_key=True, index=True)
    name             = Column(String(120), nullable=False)
    description      = Column(String(500), nullable=True)
    definition       = Column(JSON, nullable=False)
    owner_id         = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    shared_with      = Column(JSON, nullable=False, default=list)       # employee ids
    share_all_hr     = Column(Boolean, nullable=False, default=False)   # every HR user may open it
    template_key     = Column(String(40), nullable=True)                # the ready-made one it started from
    schedule         = Column(String(10), nullable=False, default="none")    # SCHEDULE_FREQUENCIES
    schedule_time    = Column(String(5), nullable=True)                 # "HH:MM", office (IST) time
    schedule_format  = Column(String(4), nullable=False, default="xlsx")
    recipients       = Column(JSON, nullable=False, default=list)       # e-mail addresses
    recipient_ids    = Column(JSON, nullable=True)                      # 35 A: people told in the app (and push)
    schedule_last_at = Column(DateTime, nullable=True)                  # office time of the last send (or of setting it)
    last_run_at      = Column(DateTime, nullable=True)                  # UTC
    created_at       = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at       = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class ReportBuilderRun(Base):
    __tablename__ = "report_builder_runs"

    id          = Column(Integer, primary_key=True, index=True)
    report_id   = Column(Integer, ForeignKey("saved_reports.id", ondelete="SET NULL"), nullable=True, index=True)
    name        = Column(String(120), nullable=False)                  # the report's name then (or "Unsaved report")
    dataset     = Column(String(30), nullable=False)
    run_by      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    format      = Column(String(4), nullable=False)                    # RUN_FORMATS
    scheduled   = Column(Boolean, nullable=False, default=False)
    rows        = Column(Integer, nullable=False, default=0)
    capped      = Column(Boolean, nullable=False, default=False)
    status      = Column(String(12), nullable=False, default="ok")     # RUN_STATUSES
    error       = Column(Text, nullable=True)
    recipients  = Column(JSON, nullable=True)
    filename    = Column(String(150), nullable=True)
    content     = Column(LargeBinary, nullable=True)                   # scheduled runs only
    size        = Column(Integer, nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)


class ReportFavourite(Base):
    """35 A: a report in someone's favourites (a library key: template:, lib:, builtin: or report:<id>)."""
    __tablename__ = "report_favourites"
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_report_favourite"),)

    id         = Column(Integer, primary_key=True, index=True)
    user_id    = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    key        = Column(String(60), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class ReportPin(Base):
    """35 A: a saved report pinned to someone's dashboard (its chart, or its first rows)."""
    __tablename__ = "report_pins"
    __table_args__ = (UniqueConstraint("user_id", "report_id", name="uq_report_pin"),)

    id         = Column(Integer, primary_key=True, index=True)
    user_id    = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    report_id  = Column(Integer, ForeignKey("saved_reports.id", ondelete="CASCADE"), nullable=False, index=True)
    position   = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
