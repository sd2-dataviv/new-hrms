"""
Phase 14 F: my profile, change requests, the directory and the org chart.

The person:
  GET    /profile/me                       my details, what is on record now, my requests
  PUT    /profile/me/settings              {directory_show_phone}
  POST   /profile/requests                 multipart: group, values (JSON), note, file (proof)
  DELETE /profile/requests/{id}            cancel my pending request
  POST   /profile/photo                    multipart: file (camera or file); DELETE removes it
HR:
  GET    /profile/requests?status=         the queue (pending by default)
  POST   /profile/requests/{id}/approve    applies it
  POST   /profile/requests/{id}/reject     {reason}
Both:
  GET    /profile/requests/{id}/proof      the person or HR
  GET    /directory?q&department&location_id[&page&page_size]
  GET    /org-chart
  GET    /profile/photo/{employee_id}?v=  the photo (colleagues: active people's)
HR: DELETE /profile/photo/{employee_id}  takes a wrong picture down (the person is told)
"""
import json
import os
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.core.fast_json import fast_get
from app.models.employee import Employee
from app.models.profile_change import STATUSES, ProfileChangeRequest
from app.services import profile_changes as svc
from app.services.audit_service import log_action
from app.services import filestore                    # 28 O: files decrypted when sent

router = APIRouter(tags=["Profile"])


class SettingsIn(BaseModel):
    directory_show_phone: Optional[bool] = None
    board_hidden: Optional[bool] = None           # 43 C: "A Colleague" on leaderboards others see


class ReasonIn(BaseModel):
    reason: Optional[str] = Field(None, max_length=300)
    note: Optional[str] = Field(None, max_length=300)      # the Inbox sends "note"


def _bank_needs_pay(db: Session, user: Employee, r: ProfileChangeRequest, request: Request) -> None:
    """Go-live Stage 3: a salary-account change (its numbers, its cheque proof, deciding it) is pay data:
    HR without pay access (an HR assistant) is refused. The person themselves still sees their own."""
    if r.group == "bank":
        from app.core.dependencies import ensure_hr_area
        ensure_hr_area(user, "pay", db, request, subject_id=r.employee_id)


def _get(db: Session, user: Employee, rid: int) -> ProfileChangeRequest:
    r = db.get(ProfileChangeRequest, rid)
    if r is None or (r.employee_id != user.id and user.role != "admin"):
        raise HTTPException(404, "Request not found")
    return r


@router.get("/profile/me")
def me(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.my_profile(db, current_user)


@router.put("/profile/me/settings")
def settings(body: SettingsIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(get_current_user)):
    if body.directory_show_phone is None and body.board_hidden is None:
        raise HTTPException(422, "Nothing to change")
    if body.directory_show_phone is not None:
        current_user.directory_show_phone = body.directory_show_phone
    if body.board_hidden is not None:
        current_user.board_hidden = body.board_hidden
    db.commit()
    if body.directory_show_phone is not None:
        log_action(db, "directory_phone_shown" if body.directory_show_phone else "directory_phone_hidden", current_user.id,
                   {}, request=request, resource_type="employee", resource_id=current_user.id)
    if body.board_hidden is not None:
        log_action(db, "board_name_hidden" if body.board_hidden else "board_name_shown", current_user.id,
                   {}, request=request, resource_type="employee", resource_id=current_user.id)
    return {"directory_show_phone": current_user.directory_show_phone, "board_hidden": current_user.board_hidden}


@router.post("/profile/requests", status_code=201)
async def create(request: Request, group: str = Form(...), values: str = Form("{}"), note: Optional[str] = Form(None),
                 file: Optional[UploadFile] = File(None), db: Session = Depends(get_db),
                 current_user: Employee = Depends(get_current_user)):
    try:
        vals = json.loads(values or "{}")
        if not isinstance(vals, dict):
            raise ValueError
    except ValueError:
        raise svc._err("values", "The new details could not be read") from None
    proof = (file.filename or "proof", await file.read(svc.MAX_FILE + 1)) if file is not None else None
    r = svc.request(db, current_user, group, vals, note, proof)
    log_action(db, "profile_change_requested", current_user.id, {"group": group}, request=request,
               resource_type="employee", resource_id=current_user.id)
    return svc.request_view(r, current_user)


@router.delete("/profile/requests/{rid}")
def cancel(rid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.request_view(svc.cancel(db, current_user, _get(db, current_user, rid)), current_user)


@router.get("/profile/requests")
def queue(status: str = "pending", db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    q = db.query(ProfileChangeRequest)
    if status in STATUSES:
        q = q.filter(ProfileChangeRequest.status == status)
    rows = q.order_by(ProfileChangeRequest.created_at.desc() if status != "pending"
                      else ProfileChangeRequest.created_at).limit(500).all()
    return [svc.request_view(r, current_user) for r in rows]


@router.post("/profile/requests/{rid}/approve")
def approve(rid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    r = _get(db, current_user, rid)
    _bank_needs_pay(db, current_user, r, request)
    return svc.request_view(svc.approve(db, current_user, r), current_user)


@router.post("/profile/requests/{rid}/reject")
def reject(rid: int, body: ReasonIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_admin)):
    r = _get(db, current_user, rid)
    _bank_needs_pay(db, current_user, r, request)
    r = svc.reject(db, current_user, r, body.reason or body.note)
    log_action(db, "profile_change_rejected", current_user.id, {"employee_id": r.employee_id, "group": r.group},
               request=request, resource_type="employee", resource_id=r.employee_id)
    return svc.request_view(r, current_user)


@router.get("/profile/requests/{rid}/proof")
def proof(rid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    r = _get(db, current_user, rid)
    _bank_needs_pay(db, current_user, r, request)
    if not r.proof_stored:
        raise HTTPException(404, "No proof for this request")
    if r.employee_id != current_user.id:
        log_action(db, "profile_proof_viewed", current_user.id, {"employee_id": r.employee_id, "group": r.group},
                   request=request, resource_type="employee", resource_id=r.employee_id)
    return filestore.send(svc.proof_path(r), media_type=r.proof_type or "application/octet-stream",
                        filename=r.proof_name or "proof")


@fast_get(router, "/directory")
def directory(q: Optional[str] = None, department: Optional[str] = None, location_id: Optional[int] = None,
              db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user),
              page: Annotated[Optional[int], Query(ge=1, le=svc.DIRECTORY_PAGE_LAST)] = None,
              page_size: Annotated[int, Query(ge=1, le=svc.DIRECTORY_PAGE_MAX)] = 60):
    """With ?page=: {items, total, page, page_size, has_more, departments (page 1)}. Without: the old list
    (the first 1,000), for older callers."""
    if page is not None:
        return svc.directory_page(db, current_user, q, department, location_id, page, page_size)
    return svc.directory(db, current_user, q, department, location_id)


@fast_get(router, "/org-chart")
def org_chart(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.org_chart(db, current_user)


# ─────────────────────────────────────────────────────────────── the profile photo

def _person(db: Session, eid: int) -> Employee:
    e = db.get(Employee, eid)
    if e is None:
        raise HTTPException(404, "Person not found")
    return e


@router.post("/profile/photo")
async def set_photo(request: Request, file: UploadFile = File(...), db: Session = Depends(get_db),
                    current_user: Employee = Depends(get_current_user)):
    from app.services import profile_photo
    profile_photo.save(db, current_user, await file.read(profile_photo.MAX_BYTES + 1))
    log_action(db, "profile_photo_set", current_user.id, {}, request=request, resource_type="employee",
               resource_id=current_user.id)
    return {"photo": profile_photo.version(current_user)}


@router.delete("/profile/photo")
def remove_my_photo(request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    from app.services import profile_photo
    profile_photo.remove(db, current_user)
    log_action(db, "profile_photo_removed", current_user.id, {}, request=request, resource_type="employee",
               resource_id=current_user.id)
    return {"photo": None}


@router.get("/profile/photo/{eid}")
def photo(eid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    """?v= (the version) only names the copy: a new photo has a new one, so a day's cache is safe."""
    from app.services import profile_photo
    e = _person(db, eid)
    p = profile_photo.path(e)
    if not p or not profile_photo.can_see(current_user, e) or not os.path.isfile(p):
        raise HTTPException(404, "No photo")
    return filestore.send(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.delete("/profile/photo/{eid}")
def remove_photo(eid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    """HR takes down a wrong picture; the person is told and may set another."""
    from app.services import profile_photo
    e = _person(db, eid)
    if not e.photo_path:
        raise HTTPException(404, "No photo")
    profile_photo.remove(db, e)
    log_action(db, "profile_photo_removed", current_user.id, {"employee_id": e.id}, request=request,
               resource_type="employee", resource_id=e.id)
    if e.id != current_user.id:
        svc._tell(db, [e.id], "Profile photo removed", "HR removed your profile photo. You may set another one.",
                  "/my-profile", current_user.id)
    return {"photo": None}
