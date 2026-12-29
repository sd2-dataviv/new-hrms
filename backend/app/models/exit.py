"""
Phase 13: exits (resignation, and HR-started exits) from the request to alumni.

  ExitCase   one per leaving: who started it (the employee or HR), the kind and reason, the
             notice (policy days, the earliest last day), the agreed last day and what happens
             to a notice shortfall (waived / recovered), the manager's acknowledgement, HR's
             approval, the exit journey (clearance), the exit interview, the F&F settlement,
             the letters, when access ended and until when the alumni login works
  ExitAlert  69: someone absent many working days with no leave, or near the retirement age: HR checks
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import relationship

from app.core.database import Base

KINDS = ("resignation", "termination", "end_of_contract", "absconding", "retirement", "death", "not_confirmed",
         "other", "redundancy")
CONFIDENTIAL_KINDS = ("termination", "not_confirmed", "redundancy")     # 69: may stay hidden until HR releases them
ALERT_KINDS = ("abandonment", "retirement")
STATUSES = ("requested", "acknowledged", "approved", "completed", "withdrawn", "rejected", "cancelled")
OPEN = ("requested", "acknowledged", "approved")
REASONS = ("better_pay", "career_growth", "relocation", "family", "health", "studies", "manager", "workload",
           "culture", "retirement", "other")
SETTLEMENT_REASON = {"resignation": "resignation", "termination": "termination", "end_of_contract": "end_of_contract",
                     "absconding": "termination", "retirement": "retirement", "death": "death",
                     "not_confirmed": "termination", "other": "other", "redundancy": "redundancy"}


class ExitCase(Base):
    __tablename__ = "exit_cases"
    __table_args__ = (Index("uq_exit_open", "employee_id", unique=True,                        # one open exit
                            postgresql_where=text("status IN ('requested', 'acknowledged', 'approved')"), sqlite_where=text("status IN ('requested', 'acknowledged', 'approved')")),)

    id                 = Column(Integer, primary_key=True, index=True)
    employee_id        = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    kind               = Column(String(20), nullable=False, default="resignation")
    started_by         = Column(String(10), nullable=False, default="employee")      # employee / hr
    reason_code        = Column(String(20), nullable=True)
    reason             = Column(Text, nullable=True)
    status             = Column(String(20), nullable=False, default="requested", index=True)
    notice_days        = Column(Integer, nullable=False, default=0)                 # the policy's, when asked
    requested_last_day = Column(Date, nullable=True)
    earliest_last_day  = Column(Date, nullable=True)
    last_day           = Column(Date, nullable=True)                                # agreed (HR)
    shortfall_days     = Column(Integer, nullable=False, default=0)
    shortfall          = Column(String(10), nullable=False, default="none")         # none / waived / recovered
    manager_id         = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    manager_note       = Column(String(500), nullable=True)
    manager_last_day   = Column(Date, nullable=True)                                # a different day they propose
    manager_at         = Column(DateTime, nullable=True)
    hr_by              = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    hr_note            = Column(String(500), nullable=True)
    hr_at              = Column(DateTime, nullable=True)
    journey_id         = Column(Integer, ForeignKey("journeys.id", ondelete="SET NULL"), nullable=True)
    interview          = Column(JSON, nullable=True)                                # answers; {anonymous: true} hides them
    settlement_id      = Column(Integer, ForeignKey("final_settlements.id", ondelete="SET NULL"), nullable=True)
    settlement_override = Column(String(300), nullable=True)                        # F&F while clearance was open: why
    letters            = Column(JSON, nullable=True)                                # {relieving: document id, experience: id}
    access_off_at      = Column(DateTime, nullable=True)
    alumni_until       = Column(Date, nullable=True)
    closed_note        = Column(String(300), nullable=True)                         # withdrawn / rejected: why
    reports_to_id      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)  # 37 B4: their reportees' new manager
    confidential       = Column(Boolean, nullable=False, default=False)             # 69: HR only until released
    released_at        = Column(DateTime, nullable=True)
    released_by        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    next_of_kin        = Column(JSON, nullable=True)                                # {name, relation, phone, email, address}
    notice_pay_days    = Column(Integer, nullable=False, default=0)                 # paid in lieu of notice (F&F)
    meeting            = Column(JSON, nullable=True)                                # {at, minutes, place, note, sent_at}
    resignation_file   = Column(JSON, nullable=True)                                # §77: {stored, name, type, size, by, at}
    meetings           = Column(JSON, nullable=True)                                # §80: redundancy {manager: {...}, hr: {...}}
    created_by        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at         = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at         = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])
    manager  = relationship("Employee", foreign_keys=[manager_id])
    journey  = relationship("Journey", foreign_keys=[journey_id])

    @property
    def hidden(self) -> bool:
        """69: a confidential exit HR has not released yet."""
        return bool(self.confidential and self.released_at is None)


class ExitAlert(Base):
    __tablename__ = "exit_alerts"
    __table_args__ = (Index("uq_exit_alert_open", "employee_id", "kind", unique=True,              # one open per kind
                            postgresql_where=text("status = 'open'"), sqlite_where=text("status = 'open'")),)

    id           = Column(Integer, primary_key=True, index=True)
    employee_id  = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    kind         = Column(String(12), nullable=False)                               # abandonment / retirement
    on_date      = Column(Date, nullable=False)                                     # first absent day / the birthday
    days         = Column(Integer, nullable=False, default=0)                       # working days absent so far
    status       = Column(String(10), nullable=False, default="open", index=True)   # open / closed / started
    close_reason = Column(String(300), nullable=True)
    exit_id      = Column(Integer, ForeignKey("exit_cases.id", ondelete="SET NULL"), nullable=True)
    confirmations = Column(JSON, nullable=True)                                     # §80: {manager: {...}, kin: {...}}
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)
    closed_at    = Column(DateTime, nullable=True)
    closed_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)

    employee = relationship("Employee", foreign_keys=[employee_id])


__all__ = ["ExitCase", "ExitAlert", "KINDS", "STATUSES", "OPEN", "REASONS", "SETTLEMENT_REASON",
           "CONFIDENTIAL_KINDS", "ALERT_KINDS"]
