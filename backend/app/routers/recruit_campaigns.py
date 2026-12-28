"""§78 K: recruitment campaigns (HR).

  GET  /api/recruit/campaigns?status=&entity_id=&vacancy_id=   the campaigns, each with its numbers in brief
  POST /api/recruit/campaigns          {entity_id, name, purpose, starts_on, ends_on, budget, channel_budget, owner_id,
                                        close_posts, vacancy_ids}
  GET  /api/recruit/campaigns/{id}     the campaign, its vacancies, numbers and date history
  PUT  /api/recruit/campaigns/{id}     the same fields; date_reason when a running campaign's end moves later
  POST /api/recruit/campaigns/{id}/cancel
Hiring Reports' By Campaign: GET /api/recruit/reports/campaigns (routers/recruit_reports.py).
"""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.models.employee import Employee
from app.models.recruit_campaign import STATUSES
from app.services import recruit_campaigns as svc

router = APIRouter(prefix="/recruit/campaigns", tags=["Hiring campaigns"])


class CampaignIn(BaseModel):
    entity_id: Optional[int] = None
    name: Optional[str] = Field(None, max_length=120)
    purpose: Optional[str] = Field(None, max_length=1000)
    starts_on: Optional[date] = None
    ends_on: Optional[date] = None
    budget: Optional[float] = Field(None, ge=0, le=1_000_000_000)
    channel_budget: Optional[dict[str, Optional[float]]] = Field(None, max_length=30)
    owner_id: Optional[int] = None
    close_posts: Optional[bool] = None
    vacancy_ids: Optional[list[int]] = Field(None, max_length=200)
    date_reason: Optional[str] = Field(None, max_length=300)


@router.get("")
def campaigns(status: Optional[str] = None, entity_id: Optional[int] = None, vacancy_id: Optional[int] = None,
              db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    if status and status not in STATUSES:
        raise HTTPException(422, f"Status: {', '.join(STATUSES)}")
    return svc.listing(db, status, entity_id, vacancy_id)


@router.post("", status_code=201)
def create(body: CampaignIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    return svc.campaign_view(db, svc.save(db, user, body.model_dump(exclude_unset=True)), full=True)


@router.get("/{cid}")
def one(cid: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return svc.campaign_view(db, svc.get(db, cid), full=True)


@router.put("/{cid}")
def update(cid: int, body: CampaignIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    c = svc.save(db, user, body.model_dump(exclude_unset=True), svc.get(db, cid))
    return svc.campaign_view(db, c, full=True)


@router.post("/{cid}/cancel")
def cancel(cid: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    return svc.campaign_view(db, svc.cancel(db, user, svc.get(db, cid)), full=True)
