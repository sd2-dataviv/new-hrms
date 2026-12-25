"""
Phase 11 A: journeys, the task lists that carry a person from offer to their first
months (and, later, out). Templates are data, so each client sets up its own.

  JourneyTemplate   kind (pre-boarding / onboarding / probation / confirmation / exit),
                    conditions (entity, site, department, employment type, worker type)
  JourneyStep       one step of a template: owner, day offset from the anchor date
                    (joining day, last day), type and its settings
  JourneyOwner      who does a role's steps ("IT at the Pune site is Ravi"); a site's
                    person wins over the company-wide one; none: HR picks it up
  Journey           one run of a template for a person, from an anchor date
  JourneyTask       one step of that run: due date, assignee, status, evidence
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base

KINDS = ("preboarding", "onboarding", "probation", "confirmation", "exit")
OWNERS = ("hr", "it", "admin", "stores", "finance", "manager", "buddy", "employee", "candidate", "security")
ROLE_OWNERS = ("it", "admin", "stores", "finance", "security")  # set up under Journeys -> Owners (security: 69)
STEP_TYPES = ("checklist", "form", "upload", "acknowledge", "issue_ppe", "issue_asset", "letter", "webhook",
              "whatsapp", "assign_course")
AUTO_TYPES = ("webhook", "whatsapp", "assign_course")          # done by the system on their day; assign_course: 34 J
TASK_STATUSES = ("open", "done", "skipped", "blocked")


class JourneyTemplate(Base):
    __tablename__ = "journey_templates"

    id          = Column(Integer, primary_key=True, index=True)
    kind        = Column(String(20), nullable=False, index=True)
    name        = Column(String(120), nullable=False)
    description = Column(String(500), nullable=True)
    conditions  = Column(JSON, nullable=False, default=dict)   # {entity_id, location_id, department, employment_type, pay_basis}
    is_active   = Column(Boolean, nullable=False, default=True)
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at  = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    steps = relationship("JourneyStep", back_populates="template", cascade="all, delete-orphan",
                         order_by="JourneyStep.sort")


class JourneyStep(Base):
    __tablename__ = "journey_steps"

    id          = Column(Integer, primary_key=True, index=True)
    template_id = Column(Integer, ForeignKey("journey_templates.id", ondelete="CASCADE"), nullable=False, index=True)
    sort        = Column(Integer, nullable=False, default=0)
    title       = Column(String(200), nullable=False)
    owner       = Column(String(20), nullable=False, default="hr")
    offset_days = Column(Integer, nullable=False, default=0)
    required    = Column(Boolean, nullable=False, default=True)
    type        = Column(String(20), nullable=False, default="checklist")
    help        = Column(String(500), nullable=True)
    config      = Column(JSON, nullable=False, default=dict)   # per type: items, fields, url, message, document_type

    template = relationship("JourneyTemplate", back_populates="steps")


class JourneyOwner(Base):
    __tablename__ = "journey_owners"

    id          = Column(Integer, primary_key=True, index=True)
    owner       = Column(String(20), nullable=False)
    location_id = Column(Integer, ForeignKey("locations.id", ondelete="CASCADE"), nullable=True)   # null: everywhere
    person_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False)

    person = relationship("Employee", foreign_keys=[person_id])


class Journey(Base):
    __tablename__ = "journeys"

    id            = Column(Integer, primary_key=True, index=True)
    kind          = Column(String(20), nullable=False, index=True)
    template_id   = Column(Integer, ForeignKey("journey_templates.id", ondelete="SET NULL"), nullable=True)
    template_name = Column(String(120), nullable=False)
    employee_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=True, index=True)
    candidate_id  = Column(Integer, ForeignKey("candidates.id", ondelete="CASCADE"), nullable=True, index=True)  # 11 C
    buddy_id      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    anchor_date   = Column(Date, nullable=False)
    status        = Column(String(20), nullable=False, default="active")  # active / completed / cancelled
    note          = Column(String(300), nullable=True)
    created_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    completed_at  = Column(DateTime, nullable=True)

    employee  = relationship("Employee", foreign_keys=[employee_id])
    candidate = relationship("Candidate", foreign_keys=[candidate_id])
    buddy     = relationship("Employee", foreign_keys=[buddy_id])

    @property
    def subject_name(self) -> str | None:
        """The employee's name, or the joiner's before Day 1."""
        return self.employee.name if self.employee else (self.candidate.name if self.candidate else None)
    tasks    = relationship("JourneyTask", back_populates="journey", cascade="all, delete-orphan",
                            order_by="(JourneyTask.due_date, JourneyTask.sort)")


class JourneyTask(Base):
    __tablename__ = "journey_tasks"

    id          = Column(Integer, primary_key=True, index=True)
    journey_id  = Column(Integer, ForeignKey("journeys.id", ondelete="CASCADE"), nullable=False, index=True)
    step_id     = Column(Integer, ForeignKey("journey_steps.id", ondelete="SET NULL"), nullable=True)
    sort        = Column(Integer, nullable=False, default=0)
    title       = Column(String(200), nullable=False)
    owner       = Column(String(20), nullable=False)
    type        = Column(String(20), nullable=False)
    required    = Column(Boolean, nullable=False, default=True)
    help        = Column(String(500), nullable=True)
    config      = Column(JSON, nullable=False, default=dict)
    offset_days = Column(Integer, nullable=False, default=0)
    due_date    = Column(Date, nullable=False, index=True)
    assignee_id = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    status      = Column(String(20), nullable=False, default="open", index=True)
    note        = Column(Text, nullable=True)
    evidence    = Column(JSON, nullable=True)
    done_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    done_at     = Column(DateTime, nullable=True)
    reminded    = Column(Integer, nullable=False, default=0)                # 1 due-day reminder, 2 overdue escalation

    journey  = relationship("Journey", back_populates="tasks")
    assignee = relationship("Employee", foreign_keys=[assignee_id])
