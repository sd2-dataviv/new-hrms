"""51: the app map as an API (services/app_map.py). The same list the AI Assistant names pages from.

  GET /api/app/pages?q=&limit=   the pages the signed-in person can open: all of them, or with `q` the
                                 ones that fit those words best, each with the task that fits
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.employee import Employee
from app.services import app_map

router = APIRouter(prefix="/app", tags=["App map"])

SHOWN = ("path", "label", "where", "what")


@router.get("/pages")
def pages(q: str | None = Query(None, max_length=300), limit: int = Query(5, ge=1, le=20),
          db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    words = (q or "").strip()
    if not words:
        return {"items": [{k: p[k] for k in SHOWN} for p in app_map.pages_for(db, user)]}
    return {"items": [{k: p[k] for k in SHOWN} | ({"task": p["task"]} if p.get("task") else {})
                      for p in app_map.find(db, user, words, limit)]}
