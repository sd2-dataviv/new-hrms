"""Phase 8 C: the factory dashboard (HR: their scope; managers: their team).

  GET /factory/dashboard?date&location_id
"""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_permission
from app.core.permissions import TEAM_TIMESHEET_APPROVE
from app.models.employee import Employee
from app.services import factory_dashboard, location_service

router = APIRouter(prefix="/factory", tags=["Factory dashboard"])


@router.get("/dashboard")
def dashboard(day: Optional[date] = Query(None, alias="date"), location_id: Optional[int] = None,
              db: Session = Depends(get_db), current_user: Employee = Depends(require_permission(TEAM_TIMESHEET_APPROVE))):
    if day is None:
        loc = location_service.location_for(db, current_user)
        day = location_service.now_in(loc.timezone if loc else location_service.FALLBACK_TIMEZONE).date()
    return factory_dashboard.dashboard(db, current_user, day, location_id)
