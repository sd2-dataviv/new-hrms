"""
Phase 16 B: the company feed, announcements, celebrations and awards (see services/feed.py).

Everyone:
  GET    /feed?limit&cursor&kind              {items, next}: pinned first, then newest; praise merged in (read-only)
  GET    /feed/meta                           reactions, kinds; HR: the entities, sites, departments for the composer
  GET    /feed/posts/{id}                     one post with all its comments (counts as read)
  GET    /feed/posts/{id}/image               the photo (the sign-in header is needed: the screen fetches it as a blob)
  GET    /feed/posts/{id}/comments
  POST   /feed/posts/{id}/reactions           {kind: like / clap / heart / party}   (once each per person)
  DELETE /feed/posts/{id}/reactions/{kind}
  POST   /feed/posts/{id}/comments            {text}
  DELETE /feed/comments/{id}                  my own comment
  POST   /feed/comments/{id}/report           {reason?}  (HR's Inbox)
  GET    /feed/me/settings                    {show_birthday, show_work_anniversary, has_date_of_birth}
  PUT    /feed/me/settings                    {show_birthday?, show_work_anniversary?}
HR:
  POST   /feed/announcements                  multipart: title?, text, audience (JSON), pinned, whatsapp, image?
  GET    /feed/posts/{id}/reads               {read, total, not_read}
  POST   /feed/posts/{id}/pin  | /unpin
  POST   /feed/posts/{id}/hide | /unhide      {reason?}  (audited)
  POST   /feed/comments/{id}/hide | /unhide | /keep     (audited; keep = the report is closed)
Awards:
  GET    /awards                              HR: all; managers: open ones they can nominate for; everyone: winners
  POST   /awards                              HR {name, location_id, period: "2026-11"}
  GET    /awards/{id}/eligible                the manager's direct reports at the award's site
  POST   /awards/{id}/nominations             manager {nominee_id, reason}
  DELETE /awards/nominations/{id}             withdraw my nomination (while open)
  POST   /awards/{id}/winner                  HR {nominee_id, citation?}: the post and the certificate
  POST   /awards/{id}/cancel                  HR
"""
import json
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.models.employee import Employee
from app.services import feed as svc
from app.services import filestore                    # 28 O: files decrypted when sent

router = APIRouter(tags=["Feed and awards"])


class ReactionIn(BaseModel):
    kind: str = Field(..., max_length=10)


class CommentIn(BaseModel):
    text: str = Field("", max_length=2000)


class ReasonIn(BaseModel):
    reason: Optional[str] = Field(None, max_length=300)
    note: Optional[str] = Field(None, max_length=300)       # the Inbox sends "note"


class SettingsIn(BaseModel):
    show_birthday: Optional[bool] = None
    show_work_anniversary: Optional[bool] = None


class AwardIn(BaseModel):
    name: Optional[str] = Field(None, max_length=200)
    location_id: Optional[int] = None
    period: Optional[str] = Field(None, max_length=10)


class NominationIn(BaseModel):
    nominee_id: Optional[int] = None
    reason: Optional[str] = Field(None, max_length=2000)


class WinnerIn(BaseModel):
    nominee_id: Optional[int] = None
    citation: Optional[str] = Field(None, max_length=2000)


def _one(db: Session, user: Employee, p) -> dict:
    return svc.post_views(db, user, [p], all_comments=True)[0]


# ─────────────────────────────────────────────────────────────── the feed

@router.get("/feed")
def stream(limit: int = 20, cursor: Optional[str] = None, kind: Optional[str] = None,
           db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.stream(db, current_user, limit, cursor, kind)


@router.get("/feed/meta")
def meta(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.meta(db, current_user)


@router.get("/feed/me/settings")
def my_settings(current_user: Employee = Depends(get_current_user)):
    return svc.my_settings(current_user)


@router.put("/feed/me/settings")
def save_settings(body: SettingsIn, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(get_current_user)):
    return svc.save_settings(db, current_user, body.model_dump(), request)


@router.get("/feed/posts/{pid}")
def open_post(pid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.open_post(db, current_user, pid)


@router.get("/feed/posts/{pid}/image")
def image(pid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    p = svc.get_post(db, current_user, pid)
    if not p.image_stored:
        raise HTTPException(404, "This post has no photo")
    return filestore.send(svc.image_path(p), media_type=p.image_type or "application/octet-stream",
                        headers={"Cache-Control": "private, max-age=3600"})


@router.get("/feed/posts/{pid}/comments")
def comments(pid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.comments_of(db, current_user, pid)


@router.post("/feed/posts/{pid}/reactions")
def react(pid: int, body: ReactionIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.react(db, current_user, pid, body.kind)


@router.delete("/feed/posts/{pid}/reactions/{kind}")
def unreact(pid: int, kind: str, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.unreact(db, current_user, pid, kind)


@router.post("/feed/posts/{pid}/comments", status_code=201)
def comment(pid: int, body: CommentIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.comment_view(svc.add_comment(db, current_user, pid, body.text), current_user)


@router.delete("/feed/comments/{cid}", status_code=204)
def delete_comment(cid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    svc.delete_comment(db, current_user, cid)


@router.post("/feed/comments/{cid}/report")
def report(cid: int, request: Request, body: Optional[ReasonIn] = None, db: Session = Depends(get_db),
           current_user: Employee = Depends(get_current_user)):
    c = svc.report_comment(db, current_user, cid, (body.reason or body.note) if body else None, request)
    return {"id": c.id, "reported": True}


# ─────────────────────────────────────────────────────────────── HR

@router.post("/feed/announcements", status_code=201)
async def announce(request: Request, text: str = Form(""), title: Optional[str] = Form(None),
                   audience: Optional[str] = Form(None), pinned: bool = Form(False), whatsapp: bool = Form(False),
                   image: Optional[UploadFile] = File(None), db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    try:
        aud = json.loads(audience) if audience else None
    except ValueError:
        raise svc._err("audience", "Choose who should see it") from None
    img = (image.filename or "photo", await image.read(svc.MAX_IMAGE + 1)) if image is not None else None
    out = svc.announce(db, current_user, {"title": title, "text": text, "audience": aud, "pinned": pinned,
                                          "whatsapp": whatsapp}, img, request)
    return {**_one(db, current_user, out["post"]), "reached": out["reached"], "whatsapp_sent": out["whatsapp_sent"]}


@router.get("/feed/posts/{pid}/reads")
def reads(pid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.readers(db, current_user, pid)


@router.post("/feed/posts/{pid}/pin")
def pin(pid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return _one(db, current_user, svc.set_pinned(db, current_user, pid, True, request))


@router.post("/feed/posts/{pid}/unpin")
def unpin(pid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return _one(db, current_user, svc.set_pinned(db, current_user, pid, False, request))


@router.post("/feed/posts/{pid}/hide")
def hide_post(pid: int, request: Request, body: Optional[ReasonIn] = None, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_admin)):
    reason = (body.reason or body.note) if body else None
    return _one(db, current_user, svc.set_post_hidden(db, current_user, pid, True, reason, request))


@router.post("/feed/posts/{pid}/unhide")
def unhide_post(pid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return _one(db, current_user, svc.set_post_hidden(db, current_user, pid, False, None, request))


@router.post("/feed/comments/{cid}/hide")
def hide_comment(cid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.comment_view(svc.set_comment_hidden(db, current_user, cid, True, request), current_user)


@router.post("/feed/comments/{cid}/unhide")
def unhide_comment(cid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.comment_view(svc.set_comment_hidden(db, current_user, cid, False, request), current_user)


@router.post("/feed/comments/{cid}/keep")
def keep_comment(cid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.comment_view(svc.keep_comment(db, current_user, cid, request), current_user)


# ─────────────────────────────────────────────────────────────── awards

@router.get("/awards")
def awards(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.list_awards(db, current_user)


@router.post("/awards", status_code=201)
def create_award(body: AwardIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    return svc.award_view(db, svc.create_award(db, current_user, body.model_dump(), request), current_user)


@router.get("/awards/{aid}/eligible")
def eligible(aid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    a = svc._award(db, aid)
    return [{**svc._emp(e), "designation": e.designation, "department": e.department}
            for e in svc.eligible(db, current_user, a)]


@router.post("/awards/{aid}/nominations", status_code=201)
def nominate(aid: int, body: NominationIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(get_current_user)):
    n = svc.nominate(db, current_user, aid, body.nominee_id, body.reason, request)
    return svc.award_view(db, svc._award(db, n.award_id), current_user)


@router.delete("/awards/nominations/{nid}", status_code=204)
def withdraw(nid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    svc.withdraw(db, current_user, nid)


@router.post("/awards/{aid}/winner")
def winner(aid: int, body: WinnerIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_admin)):
    return svc.award_view(db, svc.pick_winner(db, current_user, aid, body.nominee_id, body.citation, request), current_user)


@router.post("/awards/{aid}/cancel")
def cancel(aid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.award_view(db, svc.cancel_award(db, current_user, aid, request), current_user)
