"""Shifts (the attendance policy for a working day) and the roster that assigns them.

A shift carries every rule a day is judged by: when it starts, the grace period
before a check-in is late, the lunch window, from when a sighting counts as the
check-out, the half-day and overtime thresholds, the overtime pay multipliers
and the weekly offs. The rules are read through services/shift_service.Policy.

Exactly one active shift is the default: an employee-day with no roster entry
uses it. The migration seeds it with the rules the HRMS used to hard-code, so
nothing changes until HR edits it.

A night shift ends the next calendar day (end_time <= start_time). Its punches
belong to the day the shift started; its clock times before start_time (lunch,
check-out, end) are on the next calendar day.
"""
from datetime import datetime

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, JSON, String, Time, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base


class Shift(Base):
    __tablename__ = "shifts"

    id                     = Column(Integer, primary_key=True, index=True)
    name                   = Column(String(100), nullable=False, unique=True)
    start_time             = Column(Time, nullable=False)                 # e.g. 10:00
    end_time               = Column(Time, nullable=False)                 # e.g. 19:00 (<= start: night shift)
    grace_minutes          = Column(Integer, nullable=False, default=30)  # check-in later than start + grace is late
    lunch_start            = Column(Time, nullable=False)                 # a sighting in [lunch_start, lunch_end) is lunch
    lunch_end              = Column(Time, nullable=False)
    checkout_from          = Column(Time, nullable=False)                 # a sighting from here on is the check-out
    half_day_minutes       = Column(Integer, nullable=False, default=240) # worked less than this = half day
    overtime_after_minutes = Column(Integer, nullable=False, default=540) # worked beyond this = overtime
    overtime_multiplier    = Column(Float, nullable=False, default=1.5)   # overtime pay on a working day
    holiday_ot_multiplier  = Column(Float, nullable=False, default=1.5)   # overtime pay on a holiday
    ot_min_minutes         = Column(Integer, nullable=False, default=0)   # overtime below this counts as none
    ot_round_minutes       = Column(Integer, nullable=False, default=0)   # overtime rounded down to this step
    # Unpaid break taken off a day worked from in/out punches when no break
    # was punched (and the day is at least a half day). 0 = none.
    auto_break_minutes     = Column(Integer, nullable=False, default=0)
    weekly_offs            = Column(JSON, nullable=False, default=lambda: [6])  # date.weekday(): Mon=0 .. Sun=6
    is_default             = Column(Boolean, nullable=False, default=False)
    # Phase 6 A: a shift of one entity (e.g. its Friday-Saturday weekend); null = every entity.
    # is_default with an entity = that entity's default shift.
    entity_id              = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=True, index=True)
    is_active              = Column(Boolean, nullable=False, default=True)
    created_at             = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at             = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def is_night(self) -> bool:
        return self.end_time <= self.start_time


class ShiftAssignment(Base):
    """Roster entry: `employee` works `shift` from start_date to end_date
    (inclusive; NULL = until further notice). When entries overlap, the one
    that starts latest wins, so a new assignment overrides an open-ended one
    from its start date without editing it."""
    __tablename__ = "shift_assignments"

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    shift_id    = Column(Integer, ForeignKey("shifts.id"), nullable=False, index=True)
    start_date  = Column(Date, nullable=False)
    end_date    = Column(Date, nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    created_by  = Column(Integer, ForeignKey("employees.id"), nullable=True)

    shift    = relationship("Shift")
    employee = relationship("Employee", foreign_keys=[employee_id])


class WeeklyOffOverride(Base):
    """One person's day made an off day, or a working day, against their
    shift's weekly offs (the Roster's weekly-off scheduler): e.g. retail staff
    each taking a different day off. Only that date; the shift is unchanged."""
    __tablename__ = "weekly_off_overrides"
    __table_args__ = (UniqueConstraint("employee_id", "date", name="uq_weekly_off_day"),)

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    date        = Column(Date, nullable=False)
    is_off      = Column(Boolean, nullable=False)
    set_by      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
