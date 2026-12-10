"""
Roadmap 43 B: disciplinary cases (employment relations).

  DisciplineCase     one per matter: the person, who raised it, the category, the incident, the rule broken, the
                     stage, the dates that matter (reply due, appeal due), a suspension and the outcome
  DisciplineEvent    the case's timeline: each step, letter, reply, hearing, note and file
  DisciplinePenalty  a penalty given, with its pay effect once the HR Head approves it; monthly subsistence
                     allowance lines of a suspension are kept here too (kind "subsistence")
"""
from datetime import datetime

from sqlalchemy import JSON, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base

CATEGORIES = {"attendance": "Attendance and Absence", "lateness": "Lateness", "misconduct": "Misconduct",
              "insubordination": "Insubordination", "safety": "Safety Breach", "theft_fraud": "Theft or Fraud",
              "damage": "Damage to Property", "policy": "Policy Breach", "other": "Other"}
STAGES = {"review": "Review", "show_cause": "Show-Cause", "decision": "Decision on the Reply", "inquiry": "Inquiry",
          "penalty": "Penalty", "appeal": "Appeal", "closed": "Closed"}
OUTCOMES = {"no_case": "No Case", "counselled": "Counselled", "reply_accepted": "Reply Accepted",
            "penalty": "Penalty Given", "terminated": "Terminated", "withdrawn": "Withdrawn",
            "set_aside": "Penalty Set Aside"}
PENALTY_KINDS = {"oral_warning": "Oral Warning", "written_warning": "Written Warning",
                 "final_warning": "Final Warning", "fine": "Fine", "suspension": "Suspension Without Pay",
                 "stop_increment": "Increment Stopped", "stop_promotion": "Promotion Stopped",
                 "termination": "Termination"}
WARNINGS = ("oral_warning", "written_warning", "final_warning")
PAY_PENALTIES = ("fine",)                    # need the HR Head's approval before they reach payroll


class DisciplineCase(Base):
    __tablename__ = "discipline_cases"

    id                = Column(Integer, primary_key=True, index=True)
    number            = Column(String(20), nullable=False, unique=True)                 # DC-2026-0001
    employee_id       = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    raised_by_id      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    raised_as         = Column(String(10), nullable=False, default="hr")               # hr / manager / committee
    ticket_id         = Column(Integer, ForeignKey("help_tickets.id", ondelete="SET NULL"), nullable=True)
    category          = Column(String(20), nullable=False)
    incident_date     = Column(Date, nullable=False)
    place             = Column(String(200), nullable=True)
    description       = Column(Text, nullable=False)
    witnesses         = Column(JSON, nullable=False, default=list)                      # [{employee_id?, name}]
    files             = Column(JSON, nullable=False, default=list)                      # evidence [{name, path, size}]
    policy_id         = Column(Integer, ForeignKey("hr_policies.id", ondelete="SET NULL"), nullable=True)
    policy_version    = Column(String(20), nullable=True)
    clause            = Column(Text, nullable=True)                                     # the rule broken
    country           = Column(String(2), nullable=False, default="IN")
    stage             = Column(String(12), nullable=False, default="review", index=True)
    outcome           = Column(String(16), nullable=True)
    reply_due         = Column(Date, nullable=True)
    inquiry_officer_id = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    co_worker         = Column(String(120), nullable=True)                              # who comes with the person
    appeal_authority_id = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    appeal_due        = Column(Date, nullable=True)
    suspended_from    = Column(Date, nullable=True)                                     # during the inquiry
    suspended_to      = Column(Date, nullable=True)                                     # null while it lasts
    suspension_approved_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    worker_delay_days = Column(Integer, nullable=False, default=0)                      # inquiry delay caused by the worker
    created_at        = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at        = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    closed_at         = Column(DateTime, nullable=True)

    employee = relationship("Employee", foreign_keys=[employee_id])
    events = relationship("DisciplineEvent", back_populates="case", order_by="DisciplineEvent.id",
                          cascade="all, delete-orphan")
    penalties = relationship("DisciplinePenalty", back_populates="case", order_by="DisciplinePenalty.id",
                             cascade="all, delete-orphan")


class DisciplineEvent(Base):
    __tablename__ = "discipline_events"

    id              = Column(Integer, primary_key=True, index=True)
    case_id         = Column(Integer, ForeignKey("discipline_cases.id", ondelete="CASCADE"), nullable=False, index=True)
    kind            = Column(String(20), nullable=False)          # raised / counselled / show_cause / reply / ...
    by_id           = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    at              = Column(DateTime, nullable=False, default=datetime.utcnow)
    text            = Column(Text, nullable=True)
    data            = Column(JSON, nullable=False, default=dict)
    files           = Column(JSON, nullable=False, default=list)
    document_id     = Column(Integer, ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)   # a letter
    lang            = Column(String(5), nullable=True)
    hearing_at      = Column(DateTime, nullable=True)
    acknowledged_at = Column(DateTime, nullable=True)            # the person signed for the letter

    case = relationship("DisciplineCase", back_populates="events")


class DisciplinePenalty(Base):
    __tablename__ = "discipline_penalties"

    id          = Column(Integer, primary_key=True, index=True)
    case_id     = Column(Integer, ForeignKey("discipline_cases.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    kind        = Column(String(16), nullable=False)
    amount      = Column(Float, nullable=True)                    # a fine
    days        = Column(Float, nullable=True)                    # suspension days; subsistence: paid days added
    year        = Column(Integer, nullable=True)                  # the pay month
    month       = Column(Integer, nullable=True)
    starts_on   = Column(Date, nullable=True)
    ends_on     = Column(Date, nullable=True)
    expires_on  = Column(Date, nullable=True)                     # a warning stops counting
    status      = Column(String(10), nullable=False, default="given")    # given / proposed / approved / cancelled
    note        = Column(String(500), nullable=True)
    proposed_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    approved_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    pay_ref     = Column(JSON, nullable=True)                     # {"table": "pay_deductions", "id": 5}
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)

    case = relationship("DisciplineCase", back_populates="penalties")
