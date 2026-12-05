"""Roadmap 34 K: the quarterly access review and the auditor's evidence pack. Logic in services/access_review.py
and services/evidence_pack.py."""
from datetime import date, datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.models.access_review import AccessReview, AccessReviewItem
from app.models.employee import Employee
from app.services import access_review as svc
from app.services import evidence_pack, org_scope
from app.services.audit_service import AUTHZ_DENIED, log_action, log_failure
from app.services.excel import XLSX

router = APIRouter(prefix="/access-reviews", tags=["Access review"])
evidence = APIRouter(prefix="/evidence-pack", tags=["Access review"])


class StartIn(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    due_on: Optional[date] = None


class DecideIn(BaseModel):
    decision: Literal["keep", "remove"]
    change: Optional[str] = None
    note: Optional[str] = Field(None, max_length=300)


class CloseIn(BaseModel):
    force: bool = False


def _review(db: Session, rid: int) -> AccessReview:
    r = db.get(AccessReview, rid)
    if r is None:
        raise HTTPException(404, "Review not found")
    return r


def _group_hr(request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_admin)) -> Employee:
    if not org_scope.is_group_hr(db, current_user):
        log_failure(db, AUTHZ_DENIED, current_user.id, request=request,
                    details={"reason": "group_hr_only", "path": request.url.path})
        raise HTTPException(403, "Only Group HR (an HR Head not limited to some entities) can open this")
    return current_user


@router.get("/mine")
def mine(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    """The open review's people I confirm as their manager."""
    return svc.my_items(db, current_user)


@router.get("")
def list_reviews(db: Session = Depends(get_db), current_user: Employee = Depends(_group_hr)):
    rows = db.query(AccessReview).order_by(AccessReview.id.desc()).limit(40).all()
    c = svc.counts(db, [r.id for r in rows])
    return {"reviews": [svc.review_view(db, r, c[r.id]) for r in rows],
            "may_manage": svc.is_full_group_hr(db, current_user)}


@router.post("", status_code=201)
def start(body: StartIn, request: Request, db: Session = Depends(get_db),
          current_user: Employee = Depends(require_admin)):
    return svc.review_view(db, svc.start(db, current_user, body.name, body.due_on, request))


@router.get("/{rid}")
def detail(rid: int, who: Optional[Literal["hr", "manager"]] = None, pending: bool = False,
           q: Optional[str] = Query(None, max_length=60), db: Session = Depends(get_db),
           current_user: Employee = Depends(_group_hr)):
    r = _review(db, rid)
    items = db.query(AccessReviewItem).filter(AccessReviewItem.review_id == r.id)
    if who:
        items = items.filter(AccessReviewItem.reviewer_kind == who)
    if pending:
        items = items.filter(AccessReviewItem.decision.is_(None))
    if q:
        like = f"%{q.strip()}%"
        items = items.filter(AccessReviewItem.name.ilike(like) | AccessReviewItem.email.ilike(like))
    rows = items.order_by(AccessReviewItem.decision.isnot(None), AccessReviewItem.reviewer_kind.desc(),
                          AccessReviewItem.name).limit(1000).all()
    return {"review": svc.review_view(db, r), "verify": svc.verify(r), "items": svc.items_view(db, rows, True)}


@router.post("/items/{item_id}/decide")
def decide(item_id: int, body: DecideIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(get_current_user)):
    item = db.query(AccessReviewItem).execution_options(skip_scope=True).filter(AccessReviewItem.id == item_id).first()
    if item is None:
        raise HTTPException(404, "Not found")
    svc.decide(db, current_user, item, body.decision, body.change, body.note, request)
    return svc.items_view(db, [item], current_user.role == "admin")[0]


@router.post("/{rid}/close")
def close(rid: int, body: CloseIn, request: Request, db: Session = Depends(get_db),
          current_user: Employee = Depends(require_admin)):
    r = svc.close(db, current_user, _review(db, rid), body.force, request)
    return {**svc.review_view(db, r), "verify": svc.verify(r)}


@router.post("/{rid}/cancel")
def cancel(rid: int, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_admin)):
    return svc.review_view(db, svc.cancel(db, current_user, _review(db, rid), request))


@router.get("/{rid}/export.{fmt}")
def export(rid: int, fmt: Literal["xlsx", "pdf"], request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(_group_hr)):
    r = _review(db, rid)
    body = svc.export_xlsx(db, r) if fmt == "xlsx" else svc.export_pdf(db, r)
    log_action(db, "access_review_exported", current_user.id, {"review_id": r.id, "format": fmt}, request=request,
               resource_type="access_review", resource_id=r.id)
    return Response(body, media_type=XLSX if fmt == "xlsx" else "application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="access-review-{r.id}.{fmt}"',
                             "Cache-Control": "no-store"})


@evidence.get("")
def download_evidence_pack(request: Request, start: Optional[date] = None, end: Optional[date] = None,
                  db: Session = Depends(get_db), current_user: Employee = Depends(_group_hr)):
    """The auditor's ZIP for a period (default the last 90 days). No secrets in it."""
    from app.services.privacy import iter_file
    s, e = evidence_pack.period(start, end)
    f, size, parts = evidence_pack.build(db, current_user, s, e)
    log_action(db, "evidence_pack_downloaded", current_user.id,
               {"start": s.isoformat(), "end": e.isoformat(), "files": len(parts), "bytes": size}, request=request,
               resource_type="evidence_pack")
    name = f"evidence-pack-{s:%Y%m%d}-{e:%Y%m%d}-{datetime.utcnow():%H%M}.zip"
    return StreamingResponse(iter_file(f), media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{name}"',
                                      "Content-Length": str(size), "Cache-Control": "no-store"})
