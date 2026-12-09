"""Internships and apprenticeships (roadmap §11, 2026-11-14).

  Internship        one stint of one person: intern (college / graduate) or apprentice
                    (India, Apprentices Act 1961). Dates, status, mentor, college, stipend,
                    apprentice contract; extensions kept in `history`.
  InternshipGoal    3-5 learning goals the mentor sets; marked at the reviews.
  InternshipReview  the mid and final reviews (or every 30 days for long stints) by the
                    mentor: 1-5 for learning, quality, attitude and attendance, goal
                    outcomes, a comment, the attendance summary.
  ApprenticeSite    per site: the seat quota (% of the workforce) and the stipend floors
                    per year of training that HR enters from the government's notification.

The intern sees their dates, mentor, goals and the outcome, never the ratings.
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import relationship

from app.core.database import Base

TRACKS = ("intern", "apprentice")
STATUSES = ("planned", "active", "completed", "converted", "ended_early")
RATING_KEYS = ("learning", "quality", "attitude", "attendance")
GOAL_OUTCOMES = ("achieved", "partly", "not_achieved")


class Internship(Base):
    __tablename__ = "internships"
    __table_args__ = (Index("uq_internship_current", "employee_id", unique=True,               # one not finished
                            postgresql_where=text("status IN ('planned', 'active')"), sqlite_where=text("status IN ('planned', 'active')")),)

    id            = Column(Integer, primary_key=True, index=True)
    employee_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    track         = Column(String(12), nullable=False, default="intern")
    status        = Column(String(12), nullable=False, default="active", index=True)
    start_date    = Column(Date, nullable=False)
    end_date      = Column(Date, nullable=True, index=True)          # planned; null = not set yet
    actual_end    = Column(Date, nullable=True)
    mentor_id     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    college       = Column(JSON, nullable=True)                      # {name, course, coordinator_name, coordinator_email}
    college_reports = Column(Boolean, nullable=False, default=False)  # monthly attendance to the coordinator
    stipend       = Column(Float, nullable=True)                     # a month; null / 0 = unpaid
    note          = Column(String(500), nullable=True)
    # apprentices (India)
    trade         = Column(String(80), nullable=True)
    contract_no   = Column(String(60), nullable=True)
    contract_registered_on = Column(Date, nullable=True)
    history       = Column(JSON, nullable=False, default=list)       # [{at, by, what, from, to, reason}]
    end_reason    = Column(String(500), nullable=True)
    certificate_id = Column(Integer, ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    converted_candidate_id = Column(Integer, ForeignKey("candidates.id", ondelete="SET NULL"), nullable=True)
    created_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)

    employee = relationship("Employee", foreign_keys=[employee_id])
    mentor   = relationship("Employee", foreign_keys=[mentor_id])
    goals    = relationship("InternshipGoal", back_populates="internship", cascade="all, delete-orphan",
                            order_by="InternshipGoal.sort")


class InternshipGoal(Base):
    __tablename__ = "internship_goals"

    id            = Column(Integer, primary_key=True, index=True)
    internship_id = Column(Integer, ForeignKey("internships.id", ondelete="CASCADE"), nullable=False, index=True)
    sort          = Column(Integer, nullable=False, default=0)
    title         = Column(String(200), nullable=False)
    outcome       = Column(String(14), nullable=True)                # achieved / partly / not_achieved (latest review)

    internship = relationship("Internship", back_populates="goals")


class InternshipReview(Base):
    __tablename__ = "internship_reviews"

    id            = Column(Integer, primary_key=True, index=True)
    internship_id = Column(Integer, ForeignKey("internships.id", ondelete="CASCADE"), nullable=False, index=True)
    kind          = Column(String(8), nullable=False)                # mid / final / monthly
    due_date      = Column(Date, nullable=False, index=True)
    status        = Column(String(12), nullable=False, default="open", index=True)   # open / submitted / cancelled
    ratings       = Column(JSON, nullable=True)
    goals         = Column(JSON, nullable=True)                      # {goal_id: outcome}
    comment       = Column(Text, nullable=True)
    attendance    = Column(JSON, nullable=True)
    submitted_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    submitted_at  = Column(DateTime, nullable=True)
    reminded      = Column(Integer, nullable=False, default=0)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)

    internship = relationship("Internship")


class ApprenticeSite(Base):
    __tablename__ = "apprentice_sites"

    id            = Column(Integer, primary_key=True, index=True)
    location_id   = Column(Integer, ForeignKey("locations.id", ondelete="CASCADE"), nullable=False, unique=True)
    quota_percent = Column(Float, nullable=False, default=2.5)       # Act band 2.5-15 % of the workforce
    stipend_floors = Column(JSON, nullable=False, default=dict)      # {"1": 9000, "2": 10000, ...} a month by training year
    updated_at    = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
