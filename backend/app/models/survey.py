"""
Phase 16 A: surveys and eNPS.

  Survey          the title, kind (pulse / enps / engagement / custom), the audience (entity / site / department /
                  worker type), when it opens and closes, the repeat (none / monthly / quarterly: each round is its own
                  row, linked by series_id with a round_no), anonymous (on by default), WhatsApp links (off unless HR
                  ticks it), the status draft -> scheduled -> open -> closed, and HR's edited AI summary
  SurveyQuestion  rating 1-5 / eNPS 0-10 / single or multiple choice / text; required or not; the order;
                  the text (and the choices' text) in en / hi / ar
  SurveyInvite    who was asked and whether they answered (for the reminders and "answer once")
  SurveyResponse  one per answer sheet; SurveyAnswer one per question answered

ANONYMITY (an anonymous survey):
  * survey_responses / survey_answers keep NO employee id: only the department name, the site, the entity and the
    worker type, for the results by group. respondent_id is filled only in a named survey (it says so at the top).
  * There is nothing to join an invite to a response: the response id is a random uuid (not a sequence, so its
    order is not the order people answered), the answers' key is (response, question), there is no time on a
    response (a named one keeps the day), and the invite has no answered_at / updated_at: just "answered".
  * The invite is flagged in the same request (one person answers once), but nothing the app or HR can read records
    when: invites are listed by name, responses by their random id. Database-internal row metadata (a DBA's raw
    access to physical row order or transaction ids) is outside what the app exposes, like every other table.
  * No column here is named employee_id, so services/org_scope does not filter these tables: a scoped HR head's
    results are limited by the stored entity_id instead (services/surveys.py).
"""
import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.core.langs import CONTENT_LANGS

SURVEY_KINDS = ("pulse", "enps", "engagement", "custom")
QUESTION_KINDS = ("rating", "enps", "single", "multi", "text")
SURVEY_STATUSES = ("draft", "scheduled", "open", "closed")
REPEATS = ("none", "monthly", "quarterly")
WORKER_TYPES = ("all", "worker", "staff")
LANGS = CONTENT_LANGS            # the languages HR writes question texts in
MIN_GROUP = 5                     # fewer answers than this: hidden ("Fewer than 5 answers")


def _uuid() -> str:
    return uuid.uuid4().hex


class Survey(Base):
    __tablename__ = "surveys"

    id             = Column(Integer, primary_key=True, index=True)
    title          = Column(String(160), nullable=False)
    intro          = Column(JSON, nullable=True)                                 # {en, hi, ar}
    kind           = Column(String(12), nullable=False, default="custom")
    anonymous      = Column(Boolean, nullable=False, default=True)
    whatsapp       = Column(Boolean, nullable=False, default=False)
    entity_ids     = Column(JSON, nullable=False, default=list)                  # empty = all
    location_ids   = Column(JSON, nullable=False, default=list)
    department_ids = Column(JSON, nullable=False, default=list)
    worker_type    = Column(String(10), nullable=False, default="all")           # all / worker / staff
    opens_on       = Column(Date, nullable=True)
    closes_on      = Column(Date, nullable=True)                                 # the last day to answer
    repeat         = Column(String(10), nullable=False, default="none")          # none / monthly / quarterly
    series_id      = Column(Integer, nullable=True, index=True)                  # the first round's id
    round_no       = Column(Integer, nullable=False, default=1)
    status         = Column(String(10), nullable=False, default="draft", index=True)
    summary        = Column(Text, nullable=True)                                 # HR's (edited) summary of the comments
    summary_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    summary_at     = Column(DateTime, nullable=True)
    shared_at      = Column(DateTime, nullable=True)                             # posted to the feed
    created_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)
    opened_at      = Column(DateTime, nullable=True)
    closed_at      = Column(DateTime, nullable=True)

    questions = relationship("SurveyQuestion", order_by="SurveyQuestion.position", cascade="all, delete-orphan")


class SurveyQuestion(Base):
    __tablename__ = "survey_questions"

    id        = Column(Integer, primary_key=True, index=True)
    survey_id = Column(Integer, ForeignKey("surveys.id", ondelete="CASCADE"), nullable=False, index=True)
    position  = Column(Integer, nullable=False, default=0)
    kind      = Column(String(10), nullable=False)                               # rating / enps / single / multi / text
    text      = Column(JSON, nullable=False)                                     # {en, hi, ar}
    options   = Column(JSON, nullable=False, default=list)                       # [{key, text: {en, hi, ar}}]
    required  = Column(Boolean, nullable=False, default=True)


class SurveyInvite(Base):
    """Who was asked, and whether they answered. No time of answering: see the module docstring."""
    __tablename__ = "survey_invites"
    __table_args__ = (UniqueConstraint("survey_id", "employee_id", name="uq_survey_invite"),)

    id          = Column(Integer, primary_key=True, index=True)
    survey_id   = Column(Integer, ForeignKey("surveys.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    answered    = Column(Boolean, nullable=False, default=False)

    employee = relationship("Employee", foreign_keys=[employee_id])


class SurveyResponse(Base):
    """One answer sheet. Anonymous: no person, no time; only the groups used to slice the results."""
    __tablename__ = "survey_responses"

    id            = Column(String(32), primary_key=True, default=_uuid)          # random: no answering order
    survey_id     = Column(Integer, ForeignKey("surveys.id", ondelete="CASCADE"), nullable=False, index=True)
    respondent_id = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)   # named surveys only
    department    = Column(String(120), nullable=True)
    location_id   = Column(Integer, nullable=True)
    entity_id     = Column(Integer, nullable=True)
    worker_type   = Column(String(10), nullable=False, default="staff")          # worker / staff
    submitted_on  = Column(Date, nullable=True)                                  # named surveys only (the day)

    respondent = relationship("Employee", foreign_keys=[respondent_id])


class SurveyAnswer(Base):
    __tablename__ = "survey_answers"

    response_id = Column(String(32), ForeignKey("survey_responses.id", ondelete="CASCADE"), primary_key=True)
    question_id = Column(Integer, ForeignKey("survey_questions.id", ondelete="CASCADE"), primary_key=True)
    survey_id   = Column(Integer, ForeignKey("surveys.id", ondelete="CASCADE"), nullable=False, index=True)
    number      = Column(Integer, nullable=True)                                 # rating 1-5, eNPS 0-10
    choices     = Column(JSON, nullable=True)                                    # [keys] (single: one)
    text        = Column(Text, nullable=True)
