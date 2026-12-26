"""
§75 (§66 phase 9): the outside LMS ("SV University"). The connector's settings are the system root's
(AppSetting "lms.connector"); the sync state is AppSetting "lms.state".

  LmsCourse      a course in the LMS catalogue, as last read; course_id: the HRMS course it is mapped to
  LmsCompletion  a completion the LMS reported (by its API or a file HR imported): matched to a person and a
                 mapped course and applied, or kept with the reason (nothing is thrown away)
  LmsSyncRun     one sync or file import: when, the result, the cursor before and after, the counts
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text

from app.core.database import Base

COMPLETION_STATUSES = ("applied", "already_passed", "no_person", "not_mapped", "ignored")
SYNC_TRIGGERS = ("schedule", "manual", "file")


class LmsCourse(Base):
    __tablename__ = "lms_courses"

    id                = Column(Integer, primary_key=True, index=True)
    external_id       = Column(String(120), nullable=False, unique=True)
    title             = Column(String(300), nullable=False)
    description       = Column(Text, nullable=True)
    url               = Column(String(500), nullable=True)
    category          = Column(String(100), nullable=True)
    minutes           = Column(Integer, nullable=True)
    active            = Column(Boolean, nullable=False, default=True)     # false: no longer in the LMS
    remote_updated_at = Column(DateTime, nullable=True)
    first_seen_at     = Column(DateTime, nullable=False, default=datetime.utcnow)
    last_seen_at      = Column(DateTime, nullable=False, default=datetime.utcnow)
    changed           = Column(JSON, nullable=False, default=dict)        # {field: {from, to}} waiting for HR
    course_id         = Column(Integer, ForeignKey("courses.id", ondelete="SET NULL"), nullable=True, unique=True)


class LmsCompletion(Base):
    __tablename__ = "lms_completions"

    id                 = Column(Integer, primary_key=True, index=True)
    external_key       = Column(String(120), nullable=False, unique=True)   # the LMS id, else person + course + day
    external_user      = Column(String(254), nullable=True)                 # the e-mail or employee code sent
    external_course_id = Column(String(120), nullable=True)
    lms_course_id      = Column(Integer, ForeignKey("lms_courses.id", ondelete="SET NULL"), nullable=True, index=True)
    employee_id        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    assignment_id      = Column(Integer, ForeignKey("course_assignments.id", ondelete="SET NULL"), nullable=True)
    completed_at       = Column(DateTime, nullable=False)
    score              = Column(Float, nullable=True)
    status             = Column(String(15), nullable=False, index=True)      # COMPLETION_STATUSES
    reason             = Column(String(200), nullable=True)
    source             = Column(String(5), nullable=False, default="api")    # api / file
    sync_run_id        = Column(Integer, ForeignKey("lms_sync_runs.id", ondelete="SET NULL"), nullable=True)
    received_at        = Column(DateTime, nullable=False, default=datetime.utcnow)
    applied_at         = Column(DateTime, nullable=True)
    applied_by         = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)


class LmsSyncRun(Base):
    __tablename__ = "lms_sync_runs"

    id            = Column(Integer, primary_key=True, index=True)
    trigger       = Column(String(10), nullable=False, default="schedule")   # SYNC_TRIGGERS
    started_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    finished_at   = Column(DateTime, nullable=True)
    ok            = Column(Boolean, nullable=True)
    error         = Column(String(300), nullable=True)
    cursor_before = Column(String(40), nullable=True)
    cursor_after  = Column(String(40), nullable=True)
    pages         = Column(Integer, nullable=False, default=0)
    counts        = Column(JSON, nullable=False, default=dict)
    file_sha256   = Column(String(64), nullable=True)
    note          = Column(String(300), nullable=True)
    by_id         = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
