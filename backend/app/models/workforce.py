"""
§74 (§66 phase 8): effective-dated history for the workforce reports.

  EmploymentEvent        one dated change to a person's job or status (company, site, department, division,
                         designation, grade, manager, employment type, status, on the rolls). Caught when any code
                         writes those fields (services/employment_history.py); never edited, only replaced by an
                         audited correction (the old row keeps replaced_by_id). The state on a day = the events up
                         to that day, folded in date order.
  ApplicationStageEvent  one move of an application from a stage to another, with its time (time per stage).
                         No column is named employee_id (org_scope would treat it as an employee's row).
"""
from datetime import datetime

from sqlalchemy import JSON, Column, Date, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base

# the employee fields kept (event after / before use these keys; entity_id is the site's company then)
TRACKED = ("location_id", "division_id", "department_id", "designation", "grade_id", "reporting_manager_id",
           "employment_type", "employment_status", "is_active")
KEYS = ("entity_id", "location_id", "division_id", "department_id", "department", "designation", "grade_id",
        "reporting_manager_id", "employment_type", "employment_status", "employed")
EVENT_KINDS = ("hire", "change", "status", "type", "leave", "rehire", "correction")
EVENT_SOURCES = ("auto", "job_change", "exit", "probation", "hire", "backfill", "correction", "reconcile")
STAGE_SOURCES = ("live", "backfill", "partial")


class EmploymentEvent(Base):
    __tablename__ = "employment_events"
    __table_args__ = (Index("ix_employment_events_person_day", "employee_id", "effective_date"),)

    id             = Column(Integer, primary_key=True, index=True)
    employee_id    = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    effective_date = Column(Date, nullable=False)
    kind           = Column(String(12), nullable=False, default="change")
    after          = Column(JSON, nullable=False)                    # {key: value} this event sets
    before         = Column(JSON, nullable=True)                     # the same keys as they were
    source         = Column(String(12), nullable=False, default="auto")
    ref_type       = Column(String(20), nullable=True)               # job_change / exit / ...
    ref_id         = Column(Integer, nullable=True)
    note           = Column(String(300), nullable=True)
    recorded_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    recorded_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    # an audited correction replaces a row (kept); the fold skips replaced rows
    replaced_by_id = Column(Integer, ForeignKey("employment_events.id", ondelete="SET NULL"), nullable=True)
    replaced_at    = Column(DateTime, nullable=True)

    employee = relationship("Employee", foreign_keys=[employee_id])
    replaced_by = relationship("EmploymentEvent", remote_side=[id], foreign_keys=[replaced_by_id])


class ApplicationStageEvent(Base):
    __tablename__ = "application_stage_events"
    __table_args__ = (Index("ix_application_stage_events_app_at", "application_id", "at"),)

    id             = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True)
    vacancy_id     = Column(Integer, nullable=True, index=True)
    entity_id      = Column(Integer, nullable=True, index=True)
    from_stage     = Column(String(12), nullable=True)               # null: the application was made
    to_stage       = Column(String(12), nullable=False)
    at             = Column(DateTime, nullable=False, default=datetime.utcnow)
    source         = Column(String(8), nullable=False, default="live")

    application = relationship("Application", foreign_keys=[application_id])


__all__ = ["EmploymentEvent", "ApplicationStageEvent", "TRACKED", "KEYS", "EVENT_KINDS", "EVENT_SOURCES",
           "STAGE_SOURCES"]
