"""
Roadmap 43 C + D: KPI history, leaderboards and team figures.

  GoalUpdate          each change to a goal, KPI or key result's value: who, from, to, when and a comment
  Leaderboard         HR's board: who is in it, the period, the measures with weights, who sees it, top N
  LeaderboardSnapshot a closed period's ranks, kept so later corrections never change them
  TeamMetricSnapshot  a team's measure for a month (the nightly job), so past months stay as they were
"""
from datetime import datetime

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint

from app.core.database import Base

BOARD_PERIODS = ("month", "quarter")
BOARD_KINDS = ("people", "teams")
BOARD_VISIBILITY = ("members", "managers")
TEAM_KINDS = ("department", "site", "line", "manager")


class GoalUpdate(Base):
    __tablename__ = "goal_updates"

    id          = Column(Integer, primary_key=True, index=True)
    goal_id     = Column(Integer, ForeignKey("goals.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    by_id       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    from_value  = Column(Float, nullable=True)
    to_value    = Column(Float, nullable=False)
    comment     = Column(String(500), nullable=True)
    source      = Column(String(12), nullable=False, default="progress")   # progress / checkin / key_result
    created_at  = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)


class Leaderboard(Base):
    __tablename__ = "leaderboards"

    id           = Column(Integer, primary_key=True, index=True)
    name         = Column(String(100), nullable=False)
    description  = Column(Text, nullable=True)
    kind         = Column(String(8), nullable=False, default="people")       # people / teams
    team_by      = Column(String(12), nullable=True)                         # teams: department / site / line
    scope        = Column(JSON, nullable=False, default=dict)                # {location_ids, departments, manager_id, designations}
    period       = Column(String(8), nullable=False, default="month")
    measures     = Column(JSON, nullable=False, default=list)                # [{"key", "weight"}]
    visibility   = Column(String(8), nullable=False, default="members")
    top_n        = Column(Integer, nullable=False, default=10)
    post_to_feed = Column(Boolean, nullable=False, default=False)
    starter      = Column(String(30), nullable=True)                         # which starter board it came from
    is_active    = Column(Boolean, nullable=False, default=True, index=True)
    created_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at   = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at   = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class LeaderboardSnapshot(Base):
    __tablename__ = "leaderboard_snapshots"
    __table_args__ = (UniqueConstraint("leaderboard_id", "period_start", name="uq_board_snapshot"),)

    id             = Column(Integer, primary_key=True, index=True)
    leaderboard_id = Column(Integer, ForeignKey("leaderboards.id", ondelete="CASCADE"), nullable=False, index=True)
    period_start   = Column(Date, nullable=False)
    period_end     = Column(Date, nullable=False)
    rows           = Column(JSON, nullable=False, default=list)
    left_out       = Column(Integer, nullable=False, default=0)
    post_id        = Column(Integer, ForeignKey("feed_posts.id", ondelete="SET NULL"), nullable=True)
    created_at     = Column(DateTime, default=datetime.utcnow, nullable=False)


class TeamMetricSnapshot(Base):
    """One measure of one team for one month (long form: the report builder and the 6-month lines read it as is)."""
    __tablename__ = "team_metric_snapshots"
    __table_args__ = (UniqueConstraint("kind", "key", "month", "measure", name="uq_team_metric_month"),)

    id          = Column(Integer, primary_key=True, index=True)
    kind        = Column(String(12), nullable=False)
    key         = Column(String(64), nullable=False)
    name        = Column(String(160), nullable=False)
    month       = Column(Date, nullable=False, index=True)
    measure     = Column(String(30), nullable=False)
    value       = Column(Float, nullable=False)
    target      = Column(Float, nullable=True)
    below       = Column(Boolean, nullable=False, default=False)          # worse than the target
    people      = Column(Integer, nullable=False, default=0)
    computed_at = Column(DateTime, default=datetime.utcnow, nullable=False)
