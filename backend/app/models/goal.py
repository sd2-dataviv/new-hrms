from datetime import datetime

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base

GOAL_STATUSES = ("active", "achieved", "missed", "cancelled")
GOAL_CATEGORIES = ("performance", "kpi", "training", "development")

# Statuses an employee may set on their own goal. Achieved/missed are derived
# from progress or decided by a manager — self-declaring "achieved" on a goal
# with 10% progress would make the metric meaningless.
EMPLOYEE_SETTABLE_STATUSES = ()


class Goal(Base):
    """A measurable objective: a performance goal, a KPI, or a training item.

    One table rather than three because they differ only by `category` — all
    are "a target, a current value, and a deadline". Separate tables would
    triple the access-control surface for no gain.
    """

    __tablename__ = "goals"

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False, index=True)
    assigned_by = Column(Integer, ForeignKey("employees.id"), nullable=True)
    # Phase 15 C: a key result of this objective (an OKR); null for a plain goal / KPI
    objective_id = Column(Integer, ForeignKey("objectives.id", ondelete="SET NULL"), nullable=True, index=True)

    title       = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    category    = Column(String(20), default="performance", nullable=False, index=True)

    # Progress is measured, not guessed: target_value with a unit, and the
    # current value updated as work proceeds.
    target_value  = Column(Float, nullable=False, default=100.0)
    current_value = Column(Float, nullable=False, default=0.0)
    unit          = Column(String(30), nullable=True)   # "%", "tickets", "hours", ...
    lower_is_better = Column(Boolean, nullable=False, default=False)   # 42: e.g. defects down to 0
    start_value     = Column(Float, nullable=True)                     # 42: where a lower-is-better one starts

    # Contribution to the employee's overall score. Two goals are rarely
    # equally important, and an unweighted average would say they are.
    weight = Column(Float, nullable=False, default=1.0)

    status     = Column(String(20), default="active", nullable=False, index=True)
    start_date = Column(Date, nullable=True)
    due_date   = Column(Date, nullable=True)

    created_at   = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at   = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    achieved_at  = Column(DateTime, nullable=True)

    employee = relationship("Employee", foreign_keys=[employee_id])
    assigner = relationship("Employee", foreign_keys=[assigned_by])

    @property
    def progress_percentage(self) -> float:
        if self.lower_is_better:                # 42: from the start value down to the target
            span = float(self.start_value or 0) - float(self.target_value or 0)
            if span <= 0:
                return 0.0
            done = (float(self.start_value or 0) - float(self.current_value or 0)) / span * 100
            return round(min(max(done, 0.0), 100.0), 1)
        if not self.target_value:
            return 0.0
        # Capped at 100: exceeding a target is good, but letting one goal score
        # 250% would let it mask every missed goal in the average.
        return round(min(self.current_value / self.target_value * 100, 100.0), 1)

    def reaches(self, value) -> bool:
        """At or past the target (below it for a lower-is-better one)."""
        v, t = float(value or 0), float(self.target_value or 0)
        return v <= t if self.lower_is_better else v >= t

    @property
    def is_overdue(self) -> bool:
        if self.due_date is None or self.status in ("achieved", "cancelled"):
            return False
        return self.due_date < datetime.utcnow().date()


# Phase 15 C: goals.objective_id points at objectives; register that table wherever goals is used
import app.models.okr  # noqa: E402,F401
