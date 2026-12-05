"""
Phase 16 B: the company feed, announcements, celebrations and awards.

feed_posts         announcement / birthday / anniversary / welcome / award / survey_result. `audience`: None =
                   everyone, else {entity_ids, location_ids, department_ids}: a person is in it when they match
                   EVERY list that is not empty (one of the ids in each). `dedupe_key` keeps a celebration to one
                   post (kind:employee:date). Hidden by HR: only HR sees it (marked)
feed_reactions     👍 like / 👏 clap / ❤️ heart / 🎉 party: each at most once per person on a post
feed_comments      reported by anyone (HR's Inbox), hidden by HR (audited), deleted by the author
post_reads         who has seen an announcement (shown in their feed or opened): "320 of 410 have read it"
awards             e.g. "Employee of the month" for a site and a period (2026-11); managers nominate, HR picks
award_nominations  a manager's nomination of a direct report, with a reason
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base

POST_KINDS = ("announcement", "birthday", "anniversary", "welcome", "award", "survey_result")
REACTIONS = ("like", "clap", "heart", "party")
REACTION_EMOJI = {"like": "👍", "clap": "👏", "heart": "❤️", "party": "🎉"}
AWARD_STATUSES = ("open", "decided", "cancelled")


class FeedPost(Base):
    __tablename__ = "feed_posts"

    id           = Column(Integer, primary_key=True, index=True)
    kind         = Column(String(20), nullable=False, index=True)
    author_id    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    subject_id   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    title        = Column(String(160), nullable=True)
    text         = Column(Text, nullable=False)
    image_stored = Column(String(120), nullable=True)
    image_type   = Column(String(40), nullable=True)
    audience     = Column(JSON, nullable=True)            # None = everyone
    ref          = Column(JSON, nullable=True)            # {employee_id, years, award_id, survey_id, ...}
    pinned       = Column(Boolean, nullable=False, default=False, index=True)
    whatsapp     = Column(Boolean, nullable=False, default=False)
    hidden       = Column(Boolean, nullable=False, default=False)
    hidden_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    hidden_at    = Column(DateTime, nullable=True)
    dedupe_key   = Column(String(80), nullable=True, unique=True)
    created_at   = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    author  = relationship("Employee", foreign_keys=[author_id])
    subject = relationship("Employee", foreign_keys=[subject_id])


class FeedReaction(Base):
    __tablename__ = "feed_reactions"
    __table_args__ = (UniqueConstraint("post_id", "employee_id", "kind", name="uq_feed_reaction"),)

    id          = Column(Integer, primary_key=True, index=True)
    post_id     = Column(Integer, ForeignKey("feed_posts.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    kind        = Column(String(10), nullable=False)
    created_at  = Column(DateTime, default=datetime.utcnow, nullable=False)


class FeedComment(Base):
    __tablename__ = "feed_comments"

    id            = Column(Integer, primary_key=True, index=True)
    post_id       = Column(Integer, ForeignKey("feed_posts.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    text          = Column(Text, nullable=False)
    reported      = Column(Boolean, nullable=False, default=False, index=True)
    reported_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    reported_at   = Column(DateTime, nullable=True)
    report_reason = Column(String(300), nullable=True)
    hidden        = Column(Boolean, nullable=False, default=False)
    hidden_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    hidden_at     = Column(DateTime, nullable=True)
    created_at    = Column(DateTime, default=datetime.utcnow, nullable=False)

    author = relationship("Employee", foreign_keys=[employee_id])
    post   = relationship("FeedPost", foreign_keys=[post_id])


class PostRead(Base):
    __tablename__ = "post_reads"
    __table_args__ = (UniqueConstraint("post_id", "employee_id", name="uq_post_read"),)

    id          = Column(Integer, primary_key=True, index=True)
    post_id     = Column(Integer, ForeignKey("feed_posts.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    read_at     = Column(DateTime, default=datetime.utcnow, nullable=False)


class Award(Base):
    __tablename__ = "awards"

    id          = Column(Integer, primary_key=True, index=True)
    name        = Column(String(100), nullable=False)
    location_id = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True, index=True)
    period      = Column(String(7), nullable=False, index=True)       # "2026-11"
    status      = Column(String(10), nullable=False, default="open", index=True)
    winner_id   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    citation    = Column(Text, nullable=True)                          # why they won (HR's words, or the nomination's)
    post_id     = Column(Integer, ForeignKey("feed_posts.id", ondelete="SET NULL"), nullable=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, default=datetime.utcnow, nullable=False)
    decided_at  = Column(DateTime, nullable=True)

    location = relationship("Location", foreign_keys=[location_id])
    winner   = relationship("Employee", foreign_keys=[winner_id])


class AwardNomination(Base):
    __tablename__ = "award_nominations"
    __table_args__ = (UniqueConstraint("award_id", "nominee_id", "nominated_by", name="uq_award_nomination"),)

    id           = Column(Integer, primary_key=True, index=True)
    award_id     = Column(Integer, ForeignKey("awards.id", ondelete="CASCADE"), nullable=False, index=True)
    nominee_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    nominated_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    reason       = Column(Text, nullable=False)
    created_at   = Column(DateTime, default=datetime.utcnow, nullable=False)

    nominee   = relationship("Employee", foreign_keys=[nominee_id])
    nominator = relationship("Employee", foreign_keys=[nominated_by])
