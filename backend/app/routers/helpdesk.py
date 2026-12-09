"""
Phase 14 B: helpdesk.

Everyone:
  GET  /help/categories                     what a ticket can be about
  GET  /help/articles?q=                    published help articles (HR: ?all=1 for drafts too)
  GET  /help/articles/{id}
  POST /help/suggest                        {q, category_id, ai}: matching articles / policies and a short AI answer
  POST /help/deflect                        {q, article_ids, category_id, helped}: "did this answer it?"
  POST /help/articles/{id}/feedback         {helpful}: "was this helpful?" on the article page
  GET  /help/tickets?scope=mine|queue&status=&category_id=&assigned=me|unassigned|any&breaching=1
  POST /help/tickets                        multipart: category_id, subject, description, priority, anonymous, files
  POST /help/tickets/{id}/priority          the team: low / normal / high / urgent
  GET  /help/tickets/{id}
  POST /help/tickets/{id}/messages          multipart: body, internal (team only), files
  POST /help/tickets/{id}/assign            {assignee_id}
  POST /help/tickets/{id}/status            {status: in_progress|waiting|resolved|reopen|withdrawn, note}
  POST /help/tickets/{id}/rate              {rating 1-5, comment}
  GET  /help/files/{message_id}/{index}
HR:
  POST /help/articles   PUT/DELETE /help/articles/{id}
  GET  /help/admin/categories   POST   PUT /help/admin/categories/{id}
  GET/PUT /help/settings                    working days and hours, close after N days
  GET/POST /help/committee   DELETE /help/committee/{member_id}
  GET  /help/report?start&end
"""
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_helpdesk_hr
from app.models.employee import Employee
from app.models.helpdesk import STATUSES, HelpArticle, HelpCategory, HelpCommittee, HelpMessage, HelpTicket
from app.services import helpdesk as svc
from app.services.audit_service import log_action
from app.services import filestore                    # 28 O: files decrypted when sent

router = APIRouter(prefix="/help", tags=["Helpdesk"])


class SuggestIn(BaseModel):
    q: str = Field(..., max_length=300)
    category_id: Optional[int] = None
    ai: bool = True


class DeflectIn(BaseModel):
    q: str = Field("", max_length=300)
    article_ids: list[int] = []
    category_id: Optional[int] = None
    helped: bool


class AssignIn(BaseModel):
    assignee_id: Optional[int] = None


class StatusIn(BaseModel):
    status: Literal["in_progress", "waiting", "resolved", "reopen", "withdrawn"]
    note: Optional[str] = Field(None, max_length=500)


class PriorityIn(BaseModel):
    priority: str = Field(..., max_length=10)


class RateIn(BaseModel):
    rating: int
    comment: Optional[str] = Field(None, max_length=500)


class ArticleIn(BaseModel):
    title: str = Field(..., max_length=150)
    body: str = Field(..., max_length=20000)
    category_id: Optional[int] = None
    status: Literal["draft", "published"] = "draft"


class CategoryIn(BaseModel):
    name: Optional[str] = Field(None, max_length=60)
    description: Optional[str] = Field(None, max_length=200)
    icon: Optional[str] = Field(None, max_length=30)
    owners: Optional[dict] = None
    response_hours: Optional[float] = None
    resolution_hours: Optional[float] = None
    is_active: Optional[bool] = None
    confidential: Optional[bool] = None
    sort: Optional[int] = None
    i18n: Optional[dict] = None                 # {"hi": {"name", "description"}, "ar": {...}}


class SettingsIn(BaseModel):
    days: Optional[list[int]] = None
    start: Optional[str] = None
    end: Optional[str] = None
    close_after_days: Optional[int] = None


class CommitteeIn(BaseModel):
    member_id: int


def _ticket(db: Session, user: Employee, ticket_id: int, request: Request | None = None) -> HelpTicket:
    t = db.get(HelpTicket, ticket_id)
    if t is None or not svc.can_see(db, user, t):
        raise HTTPException(404, "Ticket not found")
    if t.category.confidential and user.id != t.employee_id and request is not None:
        log_action(db, "grievance_viewed", user.id, {"ticket": t.number}, request=request,
                   resource_type="help_ticket", resource_id=t.id)
    return t


async def _files(files: Optional[list[UploadFile]]) -> list[tuple[str, bytes]]:
    out = []
    for f in files or []:
        if f is None or not getattr(f, "filename", None):
            continue
        out.append((f.filename, await f.read(svc.MAX_FILE + 1)))
    return out


# ─────────────────────────────────────────────────────────────── categories and articles

@router.get("/categories")
def categories(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return [svc.category_view(c, lang=current_user.language) for c in svc.categories(db, current_user)]


@router.get("/articles")
def articles(q: Optional[str] = None, all: bool = False, db: Session = Depends(get_db),
             current_user: Employee = Depends(get_current_user)):
    qry = db.query(HelpArticle)
    if not (all and current_user.role == "admin"):
        qry = qry.filter(HelpArticle.status == "published")
    rows = qry.order_by(HelpArticle.updated_at.desc()).limit(500).all()
    if q and q.strip():
        hits = {r["id"] for r in svc.search(db, q, limit=50) if r["kind"] == "article"}
        rows = [a for a in rows if a.id in hits]
    return [svc.article_view(a, full=False) for a in rows]


@router.get("/articles/{article_id}")
def article(article_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    a = db.get(HelpArticle, article_id)
    if a is None or (a.status != "published" and current_user.role != "admin"):
        raise HTTPException(404, "Article not found")
    if current_user.role != "admin":         # HR opening it to edit is not a read
        a.views += 1
        db.commit()
    return svc.article_view(a)


class FeedbackIn(BaseModel):
    helpful: bool


@router.post("/articles/{article_id}/feedback", status_code=204)
def article_feedback(article_id: int, payload: FeedbackIn, db: Session = Depends(get_db),
                     current_user: Employee = Depends(get_current_user)):
    """"Was this helpful?" on the article page (not a deflection: no ticket was being raised)."""
    a = db.get(HelpArticle, article_id)
    if a is None or a.status != "published":
        raise HTTPException(404, "Article not found")
    if payload.helpful:
        a.helpful += 1
    else:
        a.not_helpful += 1
    db.commit()


@router.post("/articles", status_code=201)
def create_article(payload: ArticleIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_helpdesk_hr)):
    a = svc.save_article(db, current_user, None, payload.model_dump())
    log_action(db, "help_article_created", current_user.id, {"title": a.title, "status": a.status}, request=request,
               resource_type="help_article", resource_id=a.id)
    return svc.article_view(a)


@router.put("/articles/{article_id}")
def update_article(article_id: int, payload: ArticleIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_helpdesk_hr)):
    a = db.get(HelpArticle, article_id)
    if a is None:
        raise HTTPException(404, "Article not found")
    svc.save_article(db, current_user, a, payload.model_dump())
    log_action(db, "help_article_changed", current_user.id, {"title": a.title, "status": a.status}, request=request,
               resource_type="help_article", resource_id=a.id)
    return svc.article_view(a)


@router.delete("/articles/{article_id}", status_code=204)
def delete_article(article_id: int, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_helpdesk_hr)):
    a = db.get(HelpArticle, article_id)
    if a is None:
        raise HTTPException(404, "Article not found")
    log_action(db, "help_article_deleted", current_user.id, {"title": a.title}, request=request,
               resource_type="help_article", resource_id=a.id)
    db.delete(a)
    db.commit()


@router.post("/suggest")
def suggest(payload: SuggestIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    if len(payload.q.strip()) < 3:
        return {"results": [], "answer": None, "ai": "none"}
    return svc.suggest(db, current_user, payload.q, payload.category_id, payload.ai)


@router.post("/deflect", status_code=204)
def deflect(payload: DeflectIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    svc.deflect(db, current_user, payload.q, payload.article_ids, payload.category_id, payload.helped)


# ─────────────────────────────────────────────────────────────── tickets

@router.get("/tickets")
def tickets(scope: Literal["mine", "queue"] = "mine", status: Optional[str] = None, category_id: Optional[int] = None,
            assigned: Literal["me", "unassigned", "any"] = "any", breaching: bool = False,
            db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    wanted = {s for s in status.split(",") if s in STATUSES} if status else None
    if status and not wanted:
        return []
    if scope == "mine":
        q = db.query(HelpTicket).filter(HelpTicket.employee_id == current_user.id)
        if wanted:
            q = q.filter(HelpTicket.status.in_(wanted))
        if category_id:
            q = q.filter(HelpTicket.category_id == category_id)
        rows = q.order_by(HelpTicket.updated_at.desc()).limit(500).all()
    else:
        rows = svc.queue(db, current_user, wanted, category_id, assigned)
    if scope == "mine" and assigned == "me":
        rows = [t for t in rows if t.assignee_id == current_user.id]
    elif scope == "mine" and assigned == "unassigned":
        rows = [t for t in rows if t.assignee_id is None]
    views = [svc.ticket_view(db, t, current_user, full=False) for t in rows]
    if breaching:
        views = [v for v in views if v["breaching_soon"] or v["response_breached"] or v["resolution_breached"]]
    return views


@router.post("/tickets", status_code=201)
async def create_ticket(request: Request, category_id: int = Form(...), subject: str = Form(...),
                        description: str = Form(...), priority: str = Form("normal"), anonymous: bool = Form(False),
                        files: Optional[list[UploadFile]] = File(None), db: Session = Depends(get_db),
                        current_user: Employee = Depends(get_current_user)):
    t = svc.create(db, current_user, category_id, subject, description, priority, anonymous, await _files(files))
    log_action(db, "help_ticket_raised", None if t.anonymous else current_user.id,      # anonymous: no actor, no IP
               {"ticket": t.number, "category": t.category.name} if not t.category.confidential else {"ticket": t.number},
               request=None if t.anonymous else request, resource_type="help_ticket", resource_id=t.id)
    return svc.ticket_view(db, t, current_user)


@router.get("/tickets/{ticket_id}")
def get_ticket(ticket_id: int, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(get_current_user)):
    return svc.ticket_view(db, _ticket(db, current_user, ticket_id, request), current_user)


@router.post("/tickets/{ticket_id}/messages", status_code=201)
async def post_message(ticket_id: int, body: str = Form(""), internal: bool = Form(False),
                       files: Optional[list[UploadFile]] = File(None), db: Session = Depends(get_db),
                       current_user: Employee = Depends(get_current_user)):
    t = _ticket(db, current_user, ticket_id)
    svc.reply(db, current_user, t, body, internal, await _files(files))
    db.refresh(t)
    return svc.ticket_view(db, t, current_user)


@router.post("/tickets/{ticket_id}/assign")
def assign(ticket_id: int, payload: AssignIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    t = _ticket(db, current_user, ticket_id)
    svc.assign(db, current_user, t, payload.assignee_id)
    return svc.ticket_view(db, t, current_user)


@router.post("/tickets/{ticket_id}/status")
def status(ticket_id: int, payload: StatusIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    t = _ticket(db, current_user, ticket_id)
    svc.set_status(db, current_user, t, payload.status, payload.note)
    db.refresh(t)
    return svc.ticket_view(db, t, current_user)


@router.post("/tickets/{ticket_id}/priority")
def priority(ticket_id: int, payload: PriorityIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(get_current_user)):
    t = _ticket(db, current_user, ticket_id)
    before = t.priority
    svc.set_priority(db, current_user, t, payload.priority)
    if before != t.priority:
        log_action(db, "help_ticket_priority", current_user.id, {"ticket": t.number, "from": before, "to": t.priority},
                   request=request, resource_type="help_ticket", resource_id=t.id)
    db.refresh(t)
    return svc.ticket_view(db, t, current_user)


@router.post("/tickets/{ticket_id}/rate")
def rate(ticket_id: int, payload: RateIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    t = _ticket(db, current_user, ticket_id)
    svc.rate(db, current_user, t, payload.rating, payload.comment)
    db.refresh(t)
    return svc.ticket_view(db, t, current_user)


@router.get("/files/{message_id}/{index}")
def get_file(message_id: int, index: int, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(get_current_user)):
    m = db.get(HelpMessage, message_id)
    if m is None or not m.files or not 0 <= index < len(m.files):
        raise HTTPException(404, "File not found")
    t = _ticket(db, current_user, m.ticket_id, request)                 # a grievance's file: logged as a view
    if m.kind == "note" and not svc.is_handler(db, current_user, t):
        raise HTTPException(404, "File not found")
    f = m.files[index]
    return filestore.send(svc.file_path(f["stored"]), media_type=f.get("type") or "application/octet-stream",
                        filename=f.get("name") or "file")


# ─────────────────────────────────────────────────────────────── HR settings

@router.get("/admin/categories")
def admin_categories(db: Session = Depends(get_db), _: Employee = Depends(require_helpdesk_hr)):
    return [svc.category_view(c, with_owners=True) for c in svc.categories(db, all_=True)]


def _apply_category(db: Session, c: HelpCategory, p: CategoryIn) -> None:
    from app.models.location import Location
    if p.name is not None:
        if len(p.name.strip()) < 2:
            raise svc._err("name", "A name people understand")
        same = (db.query(HelpCategory.id).filter(func.lower(HelpCategory.name) == p.name.strip().lower(),
                                                 HelpCategory.id != (c.id or 0)).first())
        if same is not None:
            raise svc._err("name", "A category with this name already exists")
        c.name = p.name.strip()
    if p.description is not None:
        c.description = p.description.strip() or None
    if p.icon is not None:
        c.icon = p.icon.strip() or None
    for f, col in (("response_hours", "response_minutes"), ("resolution_hours", "resolution_minutes")):
        v = getattr(p, f)
        if v is not None:
            if not 0.5 <= v <= 2000:
                raise svc._err(f, "Between 0.5 and 2,000 working hours")
            setattr(c, col, int(round(v * 60)))
    if c.resolution_minutes < c.response_minutes:
        raise svc._err("resolution_hours", "The solution can't be due before the first reply")
    if p.owners is not None:
        clean = {}
        for k, ids in p.owners.items():
            if k != "all" and (not str(k).isdigit() or db.get(Location, int(k)) is None):
                raise svc._err("owners", f"Unknown site: {k}")
            if ids is not None and not isinstance(ids, list):
                raise svc._err("owners", "A list of people for each site")
            ok = []
            for i in ids or []:
                if isinstance(i, bool) or not str(i).isdigit():
                    raise svc._err("owners", f"Unknown person: {i}")
                e = db.get(Employee, int(i))
                if e is None or not e.is_active:
                    raise svc._err("owners", f"Unknown person: {i}")
                ok.append(e.id)
            if ok:
                clean[str(k)] = sorted(set(ok))
        c.owners = clean
    if p.confidential is not None and c.id is not None and bool(p.confidential) != bool(c.confidential) and (
            db.query(HelpTicket.id).execution_options(skip_scope=True).filter(HelpTicket.category_id == c.id).first()):
        raise HTTPException(409, "This category has tickets: who may read them can't change now. "
                                 "Make a new category instead.")
    for f in ("is_active", "confidential", "sort"):
        v = getattr(p, f)
        if v is not None:
            setattr(c, f, v)
    if p.i18n is not None:                      # 29 A: HR's Hindi / Arabic names
        c.i18n = {lang: {"name": str(v.get("name") or "").strip()[:60],
                         "description": str(v.get("description") or "").strip()[:200] or None}
                  for lang, v in p.i18n.items() if lang in ("hi", "ar") and isinstance(v, dict)
                  and str(v.get("name") or "").strip()} or None


@router.post("/admin/categories", status_code=201)
def create_category(payload: CategoryIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_helpdesk_hr)):
    if not payload.name:
        raise svc._err("name", "A name people understand")
    c = HelpCategory(name=payload.name.strip(), owners={}, response_minutes=480, resolution_minutes=1620, sort=50)
    db.add(c)
    _apply_category(db, c, payload)
    db.commit()
    log_action(db, "help_category_created", current_user.id, {"name": c.name}, request=request,
               resource_type="help_category", resource_id=c.id)
    return svc.category_view(c, with_owners=True)


@router.put("/admin/categories/{category_id}")
def update_category(category_id: int, payload: CategoryIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_helpdesk_hr)):
    c = db.get(HelpCategory, category_id)
    if c is None:
        raise HTTPException(404, "Category not found")
    _apply_category(db, c, payload)
    db.commit()
    log_action(db, "help_category_changed", current_user.id, payload.model_dump(exclude_none=True), request=request,
               resource_type="help_category", resource_id=c.id)
    return svc.category_view(c, with_owners=True)


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), _: Employee = Depends(require_helpdesk_hr)):
    return svc.settings(db)


@router.put("/settings")
def put_settings(payload: SettingsIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_helpdesk_hr)):
    cur = svc.save_settings(db, payload.model_dump(exclude_none=True))
    log_action(db, "help_settings_changed", current_user.id, cur, request=request)
    return cur


@router.get("/committee")
def committee(db: Session = Depends(get_db), _: Employee = Depends(require_helpdesk_hr)):
    return [{"member": svc._person(c.member), "added_at": svc._iso(c.created_at)} for c in db.query(HelpCommittee)]


@router.post("/committee", status_code=201)
def add_member(payload: CommitteeIn, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_helpdesk_hr)):
    e = db.get(Employee, payload.member_id)
    if e is None or not e.is_active:
        raise svc._err("member_id", "Choose an active person")
    if db.query(HelpCommittee).filter(HelpCommittee.member_id == e.id).first():
        raise HTTPException(409, f"{e.name} is already on the committee")
    db.add(HelpCommittee(member_id=e.id, added_by=current_user.id))
    db.commit()
    log_action(db, "grievance_committee_added", current_user.id, {"member": e.name}, request=request,
               resource_type="employee", resource_id=e.id)
    return {"member": svc._person(e)}


@router.delete("/committee/{member_id}", status_code=204)
def remove_member(member_id: int, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_helpdesk_hr)):
    c = db.query(HelpCommittee).filter(HelpCommittee.member_id == member_id).first()
    if c is None:
        raise HTTPException(404, "Not on the committee")
    db.delete(c)
    db.commit()
    log_action(db, "grievance_committee_removed", current_user.id, {"member_id": member_id}, request=request,
               resource_type="employee", resource_id=member_id)


@router.get("/report")
def report(start: date, end: date, db: Session = Depends(get_db), current_user: Employee = Depends(require_helpdesk_hr)):
    if end < start or (end - start).days > 400:
        raise HTTPException(422, [{"loc": ["query", "end"], "msg": "End after start, at most about a year",
                                   "type": "value_error"}])
    return svc.report(db, start, end, current_user)
