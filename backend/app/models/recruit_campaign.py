"""
§78 K: recruitment campaigns: a named push for some vacancies over some dates, with a budget per channel.

  RecruitCampaign         company, name, purpose, dates, budget (in all and per channel), currency, status planned /
                          running / ended / cancelled, owner, close the live posts at the end, the date history
  RecruitCampaignVacancy  a vacancy in the campaign (one row per pair)

An application made while a campaign of its vacancy runs carries its id (applications.campaign_id; the latest
started campaign wins). No column here is named employee_id (org_scope would treat it as an employee's row).
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint

from app.core.database import Base

STATUSES = ("planned", "running", "ended", "cancelled")


class RecruitCampaign(Base):
    __tablename__ = "recruit_campaigns"

    id             = Column(Integer, primary_key=True, index=True)
    entity_id      = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    name           = Column(String(120), nullable=False)
    purpose        = Column(String(1000), nullable=True)
    starts_on      = Column(Date, nullable=False)
    ends_on        = Column(Date, nullable=False, index=True)
    budget         = Column(Float, nullable=True)                         # in all (blank: the channels' sum)
    channel_budget = Column(JSON, nullable=True)                          # {channel: amount}
    currency       = Column(String(3), nullable=False, default="INR")
    status         = Column(String(10), nullable=False, default="planned", index=True)
    owner_id       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    close_posts    = Column(Boolean, nullable=False, default=True)
    date_changes   = Column(JSON, nullable=True)                          # [{field, from, to, reason, by, by_name, at}]
    started_at     = Column(DateTime, nullable=True)
    ended_at       = Column(DateTime, nullable=True)
    created_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    updated_at     = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class RecruitCampaignVacancy(Base):
    __tablename__ = "recruit_campaign_vacancies"
    __table_args__ = (UniqueConstraint("campaign_id", "vacancy_id", name="uq_recruit_campaign_vacancy"),)

    id          = Column(Integer, primary_key=True, index=True)
    campaign_id = Column(Integer, ForeignKey("recruit_campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    vacancy_id  = Column(Integer, ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False, index=True)
    added_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    added_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
