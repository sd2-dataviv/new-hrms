"""
Phase 17 C: privacy (DPDP Act 2023): consent, my data, retention, legal holds and the breach log.

  Me     GET  /privacy/me                       my consent status and the notice to agree to (if any)
         POST /privacy/me/accept                {version, purposes: [optional purpose keys]}
         POST /privacy/me/withdraw              {purpose}
         GET  /privacy/me/export                a ZIP of everything held about me (3 a day, audited)
  HR     GET  /privacy/notices | /privacy/notices/template     POST /privacy/notices (a draft)
         PUT  /privacy/notices/{id}             (a draft)       DELETE /privacy/notices/{id} (a draft)
         POST /privacy/notices/{id}/publish     (the one in force; the previous is archived)
         POST /privacy/notices/{id}/archive     (taken down: nobody is asked any more)
         GET  /privacy/report                   who agreed to which version, %
         GET/PUT /privacy/retention             the retention settings
         GET  /privacy/retention/preview?days=30
         GET/POST /privacy/holds, POST /privacy/holds/{id}/release
         GET/POST /privacy/breaches, GET/PUT /privacy/breaches/{id}
  §77    GET/POST /privacy/me/requests          my data requests (access, correction, deletion, objection, other)
         GET/POST /privacy/requests             the register; POST /privacy/requests/{id}/act {action, note, ...}
         POST /privacy/requests/{id}/anonymise  GET /privacy/requests/{id}/export   GET/PUT /privacy/requests/settings
Reads are for HR (the auditor too); changes for full HR (require_privacy_hr).
"""
from datetime import date, datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin, require_privacy_hr
from app.core.langs import Lang
from app.models.employee import Employee
from app.models.privacy import ConsentNotice, DataBreach, LegalHold
from app.services import privacy as svc
from app.services import retention
from app.services.audit_service import log_action
from sqlalchemy.orm import Session

router = APIRouter(prefix="/privacy", tags=["Privacy"])


class AcceptIn(BaseModel):
    version: int
    purposes: Optional[list[str]] = None


class WithdrawIn(BaseModel):
    purpose: str = Field(..., max_length=40)


class NoticeIn(BaseModel):
    title: Optional[dict] = None
    body: Optional[dict] = None
    purposes: Optional[list] = None


class RetentionIn(BaseModel):
    enabled: Optional[bool] = None
    rejected_candidate_months: Optional[int] = None
    unmatched_face_days: Optional[int] = None
    punch_photo_days: Optional[int] = None
    anonymise_after_years: Optional[int] = None
    pay_records_years: Optional[int] = None
    audit_log_years: Optional[int] = None


class HoldIn(BaseModel):
    employee_id: int
    reason: str = Field(..., max_length=300)


class BreachIn(BaseModel):
    found_at: Optional[str] = None
    title: Optional[str] = Field(None, max_length=200)
    description: Optional[str] = Field(None, max_length=5000)
    data_affected: Optional[list[str]] = None
    people_count: Optional[int] = None
    people_ids: Optional[list[int]] = None
    severity: Optional[Literal["low", "medium", "high"]] = None
    kind: Optional[Literal["privacy", "security", "both"]] = None   # 35 B
    reported_to_board_at: Optional[str] = None
    people_told_at: Optional[str] = None
    actions: Optional[str] = Field(None, max_length=5000)
    status: Optional[Literal["open", "closed"]] = None


# ─────────────────────────────────────────────────────────────── me

@router.get("/me")
def me(lang: Optional[Lang] = None, db: Session = Depends(get_db),
       current_user: Employee = Depends(get_current_user)):
    """lang: the notice in another language than my saved one (the dialog's language switch)."""
    return {**svc.my_status(db, current_user, lang), "exports_left_today": svc.export_limit_left(db, current_user),
            "next_export_at": svc.next_export_at(db, current_user)}


@router.post("/me/accept")
def accept(body: AcceptIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(get_current_user)):
    return svc.accept(db, current_user, body.version, body.purposes, request)


@router.post("/me/withdraw")
def withdraw(body: WithdrawIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(get_current_user)):
    return svc.withdraw(db, current_user, body.purpose.strip(), request)


@router.get("/me/export")
def export(request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    if svc.export_limit_left(db, current_user) <= 0:
        raise HTTPException(429, f"You can download your data {svc.EXPORTS_PER_DAY} times in 24 hours. "
                                 "The page shows when the next one opens.")
    f, size, parts = svc.build_export(db, current_user)
    log_action(db, "my_data_exported", current_user.id, {"parts": len(parts), "bytes": size}, request=request,
               resource_type="employee", resource_id=current_user.id)
    name = f"my-data-{current_user.employee_code or current_user.id}-{datetime.utcnow():%Y%m%d}.zip"
    return StreamingResponse(svc.iter_file(f), media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{name}"',
                                      "Content-Length": str(size), "Cache-Control": "no-store"})


# ─────────────────────────────────────────────────────────────── notices (HR)

def _notice(db: Session, nid: int) -> ConsentNotice:
    n = db.get(ConsentNotice, nid)
    if n is None:
        raise HTTPException(404, "Notice not found")
    return n


@router.get("/notices")
def notices(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    report = svc.report(db)
    return {"notices": [svc.notice_view(n) for n in svc.list_notices(db)],
            "current_version": report["notice"]["version"] if report["notice"] else None,
            "accepted": report["accepted"], "total": report["total"], "percent": report["percent"]}


@router.get("/notices/template")
def template(_: Employee = Depends(require_admin)):
    return svc.draft_template()


@router.post("/notices", status_code=201)
def create_notice(body: NoticeIn, db: Session = Depends(get_db), current_user: Employee = Depends(require_privacy_hr)):
    return svc.notice_view(svc.save_notice(db, current_user, body.model_dump(exclude_none=True)))


@router.put("/notices/{nid}")
def update_notice(nid: int, body: NoticeIn, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_privacy_hr)):
    return svc.notice_view(svc.save_notice(db, current_user, body.model_dump(exclude_none=True), _notice(db, nid)))


@router.delete("/notices/{nid}", status_code=204)
def delete_notice(nid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_privacy_hr)):
    svc.delete_draft(db, current_user, _notice(db, nid))


@router.post("/notices/{nid}/publish")
def publish(nid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_privacy_hr)):
    return svc.notice_view(svc.publish(db, current_user, _notice(db, nid)))


@router.post("/notices/{nid}/archive")
def archive(nid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_privacy_hr)):
    return svc.notice_view(svc.archive(db, current_user, _notice(db, nid)))


@router.get("/report")
def report(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return svc.report(db)


# ─────────────────────────────────────────────────────────────── retention

@router.get("/retention")
def get_retention(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return {"settings": retention.settings_of(db), "defaults": retention.DEFAULTS, "labels": retention.LABELS,
            "limits": {k: list(v) for k, v in retention.LIMITS.items()}}


@router.put("/retention")
def put_retention(body: RetentionIn, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_privacy_hr)):
    return {"settings": retention.save_settings(db, current_user, body.model_dump(exclude_none=True))}


@router.get("/retention/preview")
def retention_preview(days: int = Query(retention.PREVIEW_DAYS, ge=1, le=366), db: Session = Depends(get_db),
                      _: Employee = Depends(require_admin)):
    return retention.preview(db, days=days)


# ─────────────────────────────────────────────────────────────── legal holds

@router.get("/holds")
def holds(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return svc.holds(db)


@router.post("/holds", status_code=201)
def place_hold(body: HoldIn, db: Session = Depends(get_db), current_user: Employee = Depends(require_privacy_hr)):
    h = svc.place_hold(db, current_user, body.employee_id, body.reason)
    return svc.hold_view(h, {h.employee_id: db.get(Employee, h.employee_id).name})


@router.post("/holds/{hid}/release")
def release_hold(hid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_privacy_hr)):
    h = db.get(LegalHold, hid)
    if h is None:
        raise HTTPException(404, "Hold not found")
    return svc.hold_view(svc.release_hold(db, current_user, h))


# ─────────────────────────────────────────────────────────────── breach log

def _breach(db: Session, bid: int) -> DataBreach:
    b = db.get(DataBreach, bid)
    if b is None:
        raise HTTPException(404, "Breach not found")
    return b


@router.get("/breaches")
def breaches(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    rows = db.query(DataBreach).order_by(DataBreach.found_at.desc()).limit(1000).all()
    return [svc.breach_view(b, db) for b in rows]


@router.post("/breaches", status_code=201)
def create_breach(body: BreachIn, db: Session = Depends(get_db), current_user: Employee = Depends(require_privacy_hr)):
    return svc.breach_view(svc.save_breach(db, current_user, body.model_dump(exclude_unset=True)), db)


@router.get("/breaches/{bid}")
def breach(bid: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return svc.breach_view(_breach(db, bid), db)


@router.put("/breaches/{bid}")
def update_breach(bid: int, body: BreachIn, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_privacy_hr)):
    return svc.breach_view(svc.save_breach(db, current_user, body.model_dump(exclude_unset=True), _breach(db, bid)), db)


# ─────────────────────────────────────────────────────────────── §77: the request register

class MyRequestIn(BaseModel):
    kind: Literal["access", "correction", "deletion", "objection", "other"]
    details: str = Field(..., min_length=5, max_length=4000)


class RequestIn(MyRequestIn):
    requester_name: Optional[str] = Field(None, max_length=120)
    requester_contact: Optional[str] = Field(None, max_length=150)
    employee_id: Optional[int] = None
    channel: Literal["email", "letter", "in_person", "app"] = "email"
    received_at: Optional[datetime] = None


class ActIn(BaseModel):
    action: Literal["start", "note", "extend", "done", "refuse"]
    note: Optional[str] = Field(None, max_length=4000)
    extend_to: Optional[date] = None
    owner_id: Optional[int] = None


class RequestSettingsIn(BaseModel):
    days: int = Field(..., ge=1, le=90)


def _request(db: Session, rid: int):
    from app.models.privacy import PrivacyRequest
    r = db.get(PrivacyRequest, rid)
    if r is None:
        raise HTTPException(404, "Request not found")
    return r


@router.get("/me/requests")
def my_requests(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    from app.services import privacy_requests
    return privacy_requests.mine(db, current_user)


@router.post("/me/requests", status_code=201)
def file_my_request(body: MyRequestIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(get_current_user)):
    from app.services import privacy_requests
    return privacy_requests.file_mine(db, current_user, body.kind, body.details, request=request)


@router.get("/requests/settings")
def request_settings(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    from app.services import privacy_requests
    return privacy_requests.settings_of(db)


@router.put("/requests/settings")
def put_request_settings(body: RequestSettingsIn, request: Request, db: Session = Depends(get_db),
                         current_user: Employee = Depends(require_privacy_hr)):
    from app.services import privacy_requests
    out = privacy_requests.save_settings(db, body.days)
    log_action(db, "privacy_request_settings_changed", current_user.id, out, request=request, resource_type="settings")
    return out


@router.get("/requests")
def requests_register(status: Optional[Literal["open", "done", "refused", "in_progress"]] = None,
                      kind: Optional[str] = None, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    from app.services import privacy_requests
    return privacy_requests.list_for_hr(db, status, kind)


@router.post("/requests", status_code=201)
def record_request(body: RequestIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_privacy_hr)):
    from app.services import privacy_requests
    return privacy_requests.record(db, current_user, body.model_dump(), request=request)


@router.get("/requests/{rid}")
def one_request(rid: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    from app.services import privacy_requests
    return privacy_requests.view(db, _request(db, rid))


@router.post("/requests/{rid}/act")
def act_on_request(rid: int, body: ActIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_privacy_hr)):
    from app.services import privacy_requests
    return privacy_requests.act(db, _request(db, rid), current_user, body.action, body.note, body.extend_to,
                                body.owner_id, request=request)


@router.post("/requests/{rid}/anonymise")
def anonymise_for_request(rid: int, request: Request, db: Session = Depends(get_db),
                          current_user: Employee = Depends(require_privacy_hr)):
    from app.services import privacy_requests
    return privacy_requests.anonymise(db, _request(db, rid), current_user, request=request)


@router.get("/requests/{rid}/export")
def export_for_request(rid: int, request: Request, db: Session = Depends(get_db),
                       current_user: Employee = Depends(require_privacy_hr)):
    from app.services import privacy_requests
    f, size, emp = privacy_requests.export_for(db, _request(db, rid), current_user, request=request)
    name = f"data-request-{rid}-{emp.employee_code or emp.id}-{datetime.utcnow():%Y%m%d}.zip"
    return StreamingResponse(svc.iter_file(f), media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{name}"',
                                      "Content-Length": str(size), "Cache-Control": "no-store"})
