"""
Roadmap 34 J: learning (LMS).

  Course            a course: category, pass mark and attempts, how long a pass stays valid, the skill it sets,
                    "required before work" (the safety induction), translations in `tr`
  CourseItem        one step of a course, in order: text / PDF / image / video / link, or a quiz question
                    (single or multiple choice; the right answers never leave the server)
  CourseRule        who must take a course automatically (entity / site / department / designation / worker type,
                    new joiners or everyone) and when it is due
  CourseAssignment  one person's course: due date, where it came from, status, score, attempts, certificate
  QuizAttempt       one go at the quiz (answers kept for the record)
  TrainingSession   a classroom session (workers without phones); SessionAttendee: who came, marked by the trainer
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base

CATEGORIES = ("safety", "induction", "compliance", "posh", "conduct", "privacy", "skill", "product", "sales",
              "onboarding", "security", "other")
CATEGORY_LABELS = {"safety": "Safety", "induction": "Safety induction", "compliance": "Compliance",
                   "posh": "POSH (sexual harassment)", "conduct": "Code of conduct", "privacy": "Data privacy",
                   "skill": "Skill / machine", "product": "Product training", "sales": "Sales training",
                   "onboarding": "Office onboarding", "security": "Information security",
                   "other": "Other"}
ITEM_KINDS = ("text", "pdf", "image", "video", "link", "question")
QUESTION_KINDS = ("single", "multi")
WORKER_TYPES = ("staff", "worker", "contractor", "intern")
RULE_WHO = ("new_joiners", "everyone", "hr_access")
SOURCES = ("rule", "hr", "manager", "journey", "session", "renewal", "self", "lms")   # §75: self, lms
MANDATORY_CATEGORIES = ("safety", "induction", "compliance", "posh", "conduct", "privacy", "security")   # §75
VIA = ("quiz", "items", "hr", "session", "lms")                                     # §75: how a pass came
STATUSES = ("assigned", "in_progress", "passed", "failed", "expired", "cancelled")
OPEN = ("assigned", "in_progress", "failed")
SESSION_STATUSES = ("planned", "done", "cancelled")


class Course(Base):
    __tablename__ = "courses"

    id                   = Column(Integer, primary_key=True, index=True)
    title                = Column(String(160), nullable=False)
    description          = Column(Text, nullable=True)
    category             = Column(String(20), nullable=False, default="other", index=True)
    est_minutes          = Column(Integer, nullable=True)
    pass_mark            = Column(Integer, nullable=False, default=70)          # %
    max_attempts         = Column(Integer, nullable=False, default=3)
    validity_months      = Column(Integer, nullable=True)                       # empty: never expires
    skill_id             = Column(Integer, ForeignKey("skills.id", ondelete="SET NULL"), nullable=True)
    skill_level          = Column(Integer, nullable=True)                       # 1-4 (shopfloor.SKILL_LEVELS)
    required_before_work = Column(Boolean, nullable=False, default=False)       # the safety induction
    tr                   = Column(JSON, nullable=False, default=dict)           # {lang: {title, description}}
    is_active            = Column(Boolean, nullable=False, default=True)
    mandatory            = Column(Boolean, nullable=False, default=True)       # §75: its reminders can't be turned off
    nudge_rule_id        = Column(Integer, ForeignKey("learning_nudge_rules.id", ondelete="SET NULL"), nullable=True)
    recommend            = Column(JSON, nullable=False, default=dict)          # §75: {designations, department_ids, keywords}
    created_by           = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at           = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at           = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    items = relationship("CourseItem", back_populates="course", cascade="all, delete-orphan",
                         order_by="CourseItem.sort")
    skill = relationship("Skill")


class CourseItem(Base):
    __tablename__ = "course_items"

    id          = Column(Integer, primary_key=True, index=True)
    course_id   = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    sort        = Column(Integer, nullable=False, default=0)
    kind        = Column(String(10), nullable=False, default="text")
    title       = Column(String(200), nullable=True)
    body        = Column(Text, nullable=True)                      # text, or the question
    url         = Column(String(500), nullable=True)               # a video / link (YouTube, Drive)
    file_stored = Column(String(120), nullable=True)               # encrypted under stored_documents/learning
    file_name   = Column(String(160), nullable=True)
    file_type   = Column(String(60), nullable=True)
    file_size   = Column(Integer, nullable=True)
    q_kind      = Column(String(10), nullable=True)                # single / multi
    options     = Column(JSON, nullable=True)                      # [text]
    answer      = Column(JSON, nullable=True)                      # [index]: server side only
    tr          = Column(JSON, nullable=False, default=dict)       # {lang: {title, body, url, options, file}}

    course = relationship("Course", back_populates="items")


class CourseRule(Base):
    __tablename__ = "course_rules"

    id             = Column(Integer, primary_key=True, index=True)
    course_id      = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    entity_ids     = Column(JSON, nullable=False, default=list)    # empty: all
    location_ids   = Column(JSON, nullable=False, default=list)
    department_ids = Column(JSON, nullable=False, default=list)
    designations   = Column(JSON, nullable=False, default=list)
    worker_types   = Column(JSON, nullable=False, default=list)    # WORKER_TYPES; empty: all
    who            = Column(String(12), nullable=False, default="new_joiners")
    due_days       = Column(Integer, nullable=False, default=7)
    starts_on      = Column(Date, nullable=False)
    repeat         = Column(Boolean, nullable=False, default=True)  # assigned again when a pass expires
    is_active      = Column(Boolean, nullable=False, default=True)
    created_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)

    course = relationship("Course")


class CourseAssignment(Base):
    __tablename__ = "course_assignments"

    id             = Column(Integer, primary_key=True, index=True)
    employee_id    = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    course_id      = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    due_on         = Column(Date, nullable=True, index=True)
    source         = Column(String(10), nullable=False, default="hr")
    rule_id        = Column(Integer, ForeignKey("course_rules.id", ondelete="SET NULL"), nullable=True)
    assigned_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    status         = Column(String(12), nullable=False, default="assigned", index=True)
    seen           = Column(JSON, nullable=False, default=list)    # item ids opened
    score          = Column(Integer, nullable=True)                # best %, or the trainer's
    attempts       = Column(Integer, nullable=False, default=0)
    extra_attempts = Column(Integer, nullable=False, default=0)    # allowed by a manager / HR after the last
    started_at     = Column(DateTime, nullable=True)
    completed_at   = Column(DateTime, nullable=True)
    valid_until    = Column(Date, nullable=True, index=True)
    certificate_no = Column(String(30), nullable=True, unique=True)
    session_id     = Column(Integer, ForeignKey("training_sessions.id", ondelete="SET NULL"), nullable=True)
    renewal_of_id  = Column(Integer, ForeignKey("course_assignments.id", ondelete="SET NULL"), nullable=True)
    note           = Column(String(300), nullable=True)
    completed_via  = Column(String(10), nullable=True)                 # §75: VIA; empty = before §75
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at     = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    course   = relationship("Course")
    employee = relationship("Employee", foreign_keys=[employee_id])


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"

    id            = Column(Integer, primary_key=True, index=True)
    assignment_id = Column(Integer, ForeignKey("course_assignments.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    answers       = Column(JSON, nullable=False, default=dict)     # {item id: [index]}
    score         = Column(Integer, nullable=False, default=0)
    passed        = Column(Boolean, nullable=False, default=False)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)


class TrainingSession(Base):
    __tablename__ = "training_sessions"

    id           = Column(Integer, primary_key=True, index=True)
    course_id    = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    trainer_id   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    trainer_name = Column(String(120), nullable=True)              # an outside trainer
    location_id  = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True, index=True)
    venue        = Column(String(160), nullable=True)
    starts_at    = Column(DateTime, nullable=False, index=True)    # site local time
    minutes      = Column(Integer, nullable=False, default=60)
    status       = Column(String(10), nullable=False, default="planned")
    notes        = Column(String(500), nullable=True)
    marked_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    marked_at    = Column(DateTime, nullable=True)
    created_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)

    course    = relationship("Course")
    trainer   = relationship("Employee", foreign_keys=[trainer_id])
    location  = relationship("Location")
    attendees = relationship("SessionAttendee", back_populates="session", cascade="all, delete-orphan")


class SessionAttendee(Base):
    __tablename__ = "session_attendees"
    __table_args__ = (UniqueConstraint("session_id", "employee_id", name="uq_session_attendee"),)

    id            = Column(Integer, primary_key=True, index=True)
    session_id    = Column(Integer, ForeignKey("training_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    present       = Column(Boolean, nullable=True)                 # None: not marked yet
    score         = Column(Integer, nullable=True)
    assignment_id = Column(Integer, ForeignKey("course_assignments.id", ondelete="SET NULL"), nullable=True)

    session  = relationship("TrainingSession", back_populates="attendees")
    employee = relationship("Employee", foreign_keys=[employee_id])
