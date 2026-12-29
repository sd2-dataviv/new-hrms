"""
§80 D7: yearly disclosures (related-party transactions, stock-exchange connected parties, conflicts of interest).

  DisclosureForm    HR's form: title, intro, questions (yes / no, text, a table of rows with named columns); who
                    (everyone, a grade level and above, named people; one company or all); when (on joining, yearly
                    on a date or the first business day of a month; HR may also ask now); days to answer, reminders
  DisclosureRound   one asking: yearly-2027, joining-2027 (joiners of that year are added as they join), request-N
  DisclosureAnswer  one person in one round: pending until they submit; the questions as they answered them

Answers are restricted: full HR, or a custom HR role with the "disclosures" area (services/disclosures.py).
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base

QUESTION_KINDS = ("yes_no", "text", "table")
AUDIENCES = ("everyone", "level", "people")
YEARLY = ("none", "date", "first_business_day")
ROUND_KINDS = ("joining", "yearly", "request")
STATUSES = ("pending", "submitted")


class DisclosureForm(Base):
    __tablename__ = "disclosure_forms"

    id           = Column(Integer, primary_key=True, index=True)
    entity_id    = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=True, index=True)
    title        = Column(String(160), nullable=False)
    intro        = Column(Text, nullable=True)
    questions    = Column(JSON, nullable=False, default=list)       # [{key, kind, text, help, required, columns}]
    audience     = Column(String(10), nullable=False, default="everyone")
    min_level    = Column(Integer, nullable=True)                   # audience "level": this grade level and above
    people       = Column(JSON, nullable=False, default=list)       # audience "people": employee ids
    on_joining   = Column(Boolean, nullable=False, default=False)
    yearly       = Column(String(20), nullable=False, default="none")
    yearly_month = Column(Integer, nullable=True)                   # 1-12
    yearly_day   = Column(Integer, nullable=True)                   # 1-31, yearly "date"
    due_days     = Column(Integer, nullable=False, default=14)      # days to answer once asked
    remind_days  = Column(Integer, nullable=False, default=3)       # a reminder every N days until done
    is_active    = Column(Boolean, nullable=False, default=True)
    created_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at   = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class DisclosureRound(Base):
    __tablename__ = "disclosure_rounds"
    __table_args__ = (UniqueConstraint("form_id", "key", name="uq_disclosure_round"),)

    id         = Column(Integer, primary_key=True, index=True)
    form_id    = Column(Integer, ForeignKey("disclosure_forms.id", ondelete="CASCADE"), nullable=False, index=True)
    kind       = Column(String(10), nullable=False)                 # joining / yearly / request
    key        = Column(String(40), nullable=False)                 # yearly-2027, joining-2027, request-3
    title      = Column(String(160), nullable=False)                # the form's title when it opened
    opened_on  = Column(Date, nullable=False)
    due_on     = Column(Date, nullable=True)                        # joining: each answer has its own
    note       = Column(String(500), nullable=True)                 # HR's note on a request
    opened_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    form = relationship("DisclosureForm")


class DisclosureAnswer(Base):
    __tablename__ = "disclosure_answers"
    __table_args__ = (UniqueConstraint("round_id", "employee_id", name="uq_disclosure_answer"),)

    id           = Column(Integer, primary_key=True, index=True)
    round_id     = Column(Integer, ForeignKey("disclosure_rounds.id", ondelete="CASCADE"), nullable=False, index=True)
    form_id      = Column(Integer, ForeignKey("disclosure_forms.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id  = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    status       = Column(String(10), nullable=False, default="pending", index=True)
    due_on       = Column(Date, nullable=False)
    questions    = Column(JSON, nullable=True)                      # as answered (the form may change later)
    answers      = Column(JSON, nullable=True)                      # {key: true / false / "text" / [[cell, ...]]}
    submitted_at = Column(DateTime, nullable=True)
    reminded_at  = Column(DateTime, nullable=True)
    reminders    = Column(Integer, nullable=False, default=0)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at   = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    round    = relationship("DisclosureRound")
    employee = relationship("Employee")
