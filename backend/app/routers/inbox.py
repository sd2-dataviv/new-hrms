"""Phase 10 B: the inbox (everything waiting for me) and global search.

  GET /inbox            {counts: {total, by_kind}, items: [...]}  see services/inbox.py
  GET /inbox/count      {total}  (the badge in the menu)
  GET /search?q=        {employees, places}
"""
from collections import Counter

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.fast_json import fast_get
from app.models.employee import Employee
from app.services import inbox

router = APIRouter(tags=["Inbox and search"])


@fast_get(router, "/inbox")
def my_inbox(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    items = inbox.items_for(db, current_user)
    return {"counts": {"total": len(items), "by_kind": dict(Counter(i["kind"] for i in items)),
                       "overdue": sum(1 for i in items if i["overdue"])}, "items": items}


@router.get("/inbox/count")
def my_inbox_count(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return {"total": len(inbox.items_for(db, current_user))}


@router.get("/search")
def search(q: str = Query("", max_length=80), db: Session = Depends(get_db),
           current_user: Employee = Depends(get_current_user)):
    return inbox.search(db, current_user, q)
