"""
Phase 14 B: helpdesk.

  HelpCategory    HR, Payroll, Attendance, IT, Admin, Other, Grievance (confidential): owners per site,
                  the first-response and resolution times in working minutes
  HelpTicket      a question or problem: HD-2026-0001, the person, category, site, status, the assignee,
                  the SLA due times (working hours; resolution paused while waiting for the person),
                  breaches, the rating
  HelpMessage     the conversation: replies, internal notes (never shown to the person), events, files
  HelpArticle     the help base HR writes (searched before a ticket, and by the AI suggestion)
  HelpCommittee   who sees grievances (and only they)
  HelpDeflection  "Did this answer your question?" (for the reports)

Ticket status: open → in_progress → waiting (for the person) → resolved → closed; reopened within 7 days.
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base

STATUSES = ("open", "in_progress", "waiting", "resolved", "closed")
ACTIVE = ("open", "in_progress", "waiting")
PRIORITIES = ("low", "normal", "high", "urgent")     # 42: urgent is set by HR


class HelpCategory(Base):
    __tablename__ = "help_categories"

    id                 = Column(Integer, primary_key=True, index=True)
    name               = Column(String(60), nullable=False)
    icon               = Column(String(30), nullable=True)
    description        = Column(String(200), nullable=True)
    i18n               = Column(JSON, nullable=True)       # {"hi": {"name", "description"}, "ar": {...}} (29 A)
    entity_id          = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=True)  # null: all
    confidential       = Column(Boolean, nullable=False, default=False)
    owners             = Column(JSON, nullable=False, default=dict)       # {"all": [ids], "<location id>": [ids]}
    response_minutes   = Column(Integer, nullable=False, default=480)
    resolution_minutes = Column(Integer, nullable=False, default=1620)
    sort               = Column(Integer, nullable=False, default=0)
    is_active          = Column(Boolean, nullable=False, default=True)
    created_at         = Column(DateTime, nullable=False, default=datetime.utcnow)


class HelpTicket(Base):
    __tablename__ = "help_tickets"

    id                   = Column(Integer, primary_key=True, index=True)
    number               = Column(String(20), nullable=False, unique=True)
    employee_id          = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    candidate_id         = Column(Integer, ForeignKey("candidates.id", ondelete="SET NULL"), nullable=True)  # Phase 5: for a joiner
    category_id          = Column(Integer, ForeignKey("help_categories.id", ondelete="RESTRICT"), nullable=False, index=True)
    location_id          = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True)
    subject              = Column(String(150), nullable=False)
    description          = Column(Text, nullable=False)
    priority             = Column(String(10), nullable=False, default="normal")
    status               = Column(String(15), nullable=False, default="open", index=True)
    assignee_id          = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    anonymous            = Column(Boolean, nullable=False, default=False)   # grievance: hidden from the committee

    first_response_at    = Column(DateTime, nullable=True)
    response_due         = Column(DateTime, nullable=True)
    response_remind_at   = Column(DateTime, nullable=True)
    resolution_due       = Column(DateTime, nullable=True)
    resolution_remind_at = Column(DateTime, nullable=True)
    paused_at            = Column(DateTime, nullable=True)                  # waiting for the person
    response_breached    = Column(Boolean, nullable=False, default=False)
    resolution_breached  = Column(Boolean, nullable=False, default=False)
    resolved_at          = Column(DateTime, nullable=True)
    closed_at            = Column(DateTime, nullable=True)
    reopened             = Column(Integer, nullable=False, default=0)
    rating               = Column(Integer, nullable=True)
    rating_comment       = Column(String(500), nullable=True)

    created_at           = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at           = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])
    assignee = relationship("Employee", foreign_keys=[assignee_id])
    category = relationship("HelpCategory")
    messages = relationship("HelpMessage", back_populates="ticket", cascade="all, delete-orphan",
                            order_by="HelpMessage.id")


class HelpMessage(Base):
    __tablename__ = "help_messages"

    id          = Column(Integer, primary_key=True, index=True)
    ticket_id   = Column(Integer, ForeignKey("help_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    author_id   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    kind        = Column(String(10), nullable=False, default="message")     # message / note / event
    body        = Column(Text, nullable=False)
    files       = Column(JSON, nullable=True)        # [{stored, name, type, size}]
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)

    ticket = relationship("HelpTicket", back_populates="messages")
    author = relationship("Employee", foreign_keys=[author_id])


class HelpArticle(Base):
    __tablename__ = "help_articles"

    id           = Column(Integer, primary_key=True, index=True)
    title        = Column(String(150), nullable=False)
    body         = Column(Text, nullable=False)
    category_id  = Column(Integer, ForeignKey("help_categories.id", ondelete="SET NULL"), nullable=True)
    status       = Column(String(10), nullable=False, default="draft")      # draft / published
    views        = Column(Integer, nullable=False, default=0)
    helpful      = Column(Integer, nullable=False, default=0)
    not_helpful  = Column(Integer, nullable=False, default=0)
    created_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at   = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class HelpCommittee(Base):
    __tablename__ = "help_committee"

    id          = Column(Integer, primary_key=True, index=True)
    member_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, unique=True)
    added_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)

    member = relationship("Employee", foreign_keys=[member_id])


class HelpDeflection(Base):
    __tablename__ = "help_deflections"

    id          = Column(Integer, primary_key=True, index=True)
    person_id   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    query       = Column(String(200), nullable=False)
    articles    = Column(JSON, nullable=True)          # ids shown
    category_id = Column(Integer, ForeignKey("help_categories.id", ondelete="SET NULL"), nullable=True)
    helped      = Column(Boolean, nullable=False, default=False)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
