"""
Go-live Stage 4: health checks (services/monitoring.py).

  GET /health           public, cheap: {status: ok|degraded|down} only (2026-12-08 sweep: the version,
                        backups, disk and face model are in /details). 200 for ok / degraded, 503 when
                        the database cannot be reached. Rate limited lightly (per address).
  GET /health/details   HR: every scheduled job's heartbeat, recent server errors, the disk, counts
"""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.core.rate_limit import limiter
from app.models.employee import Employee
from app.services import monitoring

router = APIRouter(prefix="/health", tags=["Health"])

HEALTH_RATE_LIMIT = "60/minute"


@router.get("")
@limiter.limit(HEALTH_RATE_LIMIT)
def health(request: Request):
    status = monitoring.health()["status"]
    return JSONResponse({"status": status}, status_code=503 if status == "down" else 200,
                        headers={"Cache-Control": "no-store"})


@router.get("/details")
def health_details(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return monitoring.details(db)
