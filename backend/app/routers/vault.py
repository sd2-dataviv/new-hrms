"""
Phase 14 D: the document vault and policy acknowledgements.

The person:
  GET  /vault/meta                         kinds (label, category), categories
  GET  /vault/me                           my documents (current + history), HR's letters, my pre-boarding files
  POST /vault/me/documents                 multipart: kind, number, issuing_country, issue_date, expiry_date, notes, file,
                                           item_key (Phase 5: a document still owed from joining)
  GET  /vault/documents/{id}/file          mine; HR (audited); a manager it was shared with (audited)
  POST /vault/documents/{id}/reveal        the full number (masked everywhere else), audited (§66 phase 6)
  GET  /vault/preboarding/{file_id}        a file I sent before joining
  GET  /vault/shared                       managers: documents HR shared with me
  GET  /vault/policies/mine                to read (pending) and read
  GET  /vault/policies/{id}                one policy (text, version, my acknowledgement)
  POST /vault/policies/{id}/ack            "I have read and accept this policy"
  GET  /vault/policies/{id}/file           its PDF
HR:
  GET  /vault/queue                        documents people added, waiting for a check
  GET  /vault/employees/{id}               one person's documents (current + history)
  POST /vault/documents/{id}/file          attach a file to a document HR added
  POST /vault/documents/{id}/verify        POST /vault/documents/{id}/reject {reason}
  PUT  /vault/documents/{id}/share         {manager_ids}  (never a restricted one)
  PUT  /vault/documents/{id}/restricted    {restricted}  (HR who see restricted documents; others: listed, no file)
  GET/PUT /vault/category-settings         §77: {settings: {category: {restricted, review_months}}}
  POST /vault/policies/{id}/publish        {require_ack, audience: {entities, locations, departments}}
  POST /vault/policies/{id}/file           the policy as a PDF
  GET  /vault/policies/{id}/status         who acknowledged, who not (%)
  POST /vault/policies/{id}/remind         to those who have not (at most once in 24 h)
"""
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.models.employee import Employee
from app.models.hr_policy import HRPolicy
from app.models.org import ID_DOCUMENT_CATEGORY, ID_DOCUMENT_KINDS, ID_DOCUMENT_LABELS, EmployeeIdDocument
from app.services import vault as svc
from app.services.audit_service import log_action
from app.services import filestore                    # 28 O: files decrypted when sent

router = APIRouter(prefix="/vault", tags=["Document vault"])


class ReasonIn(BaseModel):
    reason: Optional[str] = Field(None, max_length=300)
    note: Optional[str] = Field(None, max_length=300)      # the Inbox sends "note"


class ShareIn(BaseModel):
    manager_ids: list[int] = []


class RestrictedIn(BaseModel):
    restricted: bool


class PublishIn(BaseModel):
    require_ack: bool = True
    audience: Optional[dict] = None


@router.get("/meta")
def meta(current_user: Employee = Depends(get_current_user)):
    return {"kinds": [{"kind": k, "label": ID_DOCUMENT_LABELS[k], "category": ID_DOCUMENT_CATEGORY.get(k, "other")}
                      for k in ID_DOCUMENT_KINDS],
            "categories": svc.CATEGORY_LABELS}


@router.get("/category-settings")
def category_settings(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    """§77: per category, restricted by default and the review interval."""
    return {"labels": svc.CATEGORY_LABELS, "settings": svc.category_settings(db)}


@router.put("/category-settings")
def put_category_settings(payload: dict, request: Request, db: Session = Depends(get_db),
                          current_user: Employee = Depends(require_admin)):
    out = svc.save_category_settings(db, payload.get("settings") if isinstance(payload, dict) else None)
    log_action(db, "document_categories_changed", current_user.id, out, request=request,
               resource_type="settings", resource_id=None)
    return {"labels": svc.CATEGORY_LABELS, "settings": out}


@router.get("/me")
def me(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.mine(db, current_user)


@router.post("/me/documents", status_code=201)
async def add_mine(request: Request, kind: str = Form(...), number: str = Form(""), issuing_country: str = Form(""),
                   issue_date: str = Form(""), expiry_date: str = Form(""), notes: str = Form(""),
                   item_key: str = Form(""), file: UploadFile = File(...), db: Session = Depends(get_db),
                   current_user: Employee = Depends(get_current_user)):
    from app.services import joiner_documents
    owed = joiner_documents.owed_row(db, current_user, item_key) if item_key else None   # Phase 5: owed from joining
    data = await file.read(svc.MAX_FILE + 1)
    d = svc.add_mine(db, current_user, {"kind": kind, "number": number, "issuing_country": issuing_country,
                                        "issue_date": issue_date, "expiry_date": expiry_date, "notes": notes},
                     file.filename or "document", data, owed=owed is not None,
                     owed_prev=owed.vault_document_id if owed is not None else None)
    if owed is not None:
        joiner_documents.on_vault_upload(db, owed, d)
        db.commit()
    log_action(db, "vault_document_added", current_user.id, {"kind": d.kind}, request=request,
               resource_type="employee", resource_id=current_user.id)
    return svc.doc_view(d, current_user)


def _doc(db: Session, user: Employee, doc_id: int, request: Request | None = None) -> EmployeeIdDocument:
    d = db.get(EmployeeIdDocument, doc_id)
    if d is not None and svc.blocked(user, d):                  # Phase 5: restricted, and this HR may not open it
        svc.refuse_restricted(db, user, {"kind": d.kind, "employee_id": d.employee_id, "document_id": d.id}, request)
    if d is None or not svc.can_see(user, d):
        raise HTTPException(404, "Document not found")
    return d


@router.get("/documents/{doc_id}/file")
def doc_file(doc_id: int, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(get_current_user)):
    d = _doc(db, current_user, doc_id, request)
    if not d.file_stored:
        raise HTTPException(404, "No file for this document")
    if d.employee_id != current_user.id:                    # HR or a manager it was shared with: on the record
        log_action(db, "vault_document_viewed", current_user.id, {"employee_id": d.employee_id, "kind": d.kind},
                   request=request, resource_type="employee", resource_id=d.employee_id)
    return filestore.send(svc.path(d.file_stored), media_type=d.file_type or "application/octet-stream",
                        filename=d.file_name or "document")


@router.post("/documents/{doc_id}/reveal")
def reveal_number(doc_id: int, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(get_current_user)):
    """§66 phase 6: the document's full number, audited."""
    from app.services import field_security
    d = _doc(db, current_user, doc_id, request)
    if not d.number:
        raise HTTPException(404, "No number on this document")
    return field_security.reveal(db, current_user, d.employee_id, {"id_number": d.number}, request=request,
                                 screen=f"vault:{d.kind}")


@router.get("/preboarding/{file_id}")
def preboarding_file(file_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    from app.models.candidate import Candidate
    from app.models.preboarding import CandidateFile
    from app.services import preboarding
    f = db.get(CandidateFile, file_id)
    c = db.get(Candidate, f.candidate_id) if f is not None else None
    if f is None or c is None or c.employee_id != current_user.id or f.kind == "face":
        raise HTTPException(404, "File not found")
    return filestore.send(preboarding.file_path(f), media_type=f.content_type, filename=f.name)


@router.get("/shared")
def shared(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    rows = [d for d in db.query(EmployeeIdDocument).filter(EmployeeIdDocument.shared_with.isnot(None),
                                                            EmployeeIdDocument.superseded == False)  # noqa: E712
            if current_user.id in [int(i) for i in (d.shared_with or [])]]
    out = []
    for d in rows:
        e = db.get(Employee, d.employee_id)
        v = svc.doc_view(d, current_user)
        v["employee"] = {"id": e.id, "name": e.name, "employee_code": e.employee_code} if e else None
        out.append(v)
    return out


# ─────────────────────────────────────────────────────────────── HR: documents

@router.get("/queue")
def queue(db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    out = []
    for d in svc.queue(db):
        e = db.get(Employee, d.employee_id)
        v = svc.doc_view(d, current_user)
        v["employee"] = {"id": e.id, "name": e.name, "employee_code": e.employee_code, "department": e.department} if e else None
        out.append(v)
    return out


@router.get("/employees/{employee_id}")
def employee_docs(employee_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    e = db.get(Employee, employee_id)
    if e is None:
        raise HTTPException(404, "Employee not found")
    rows = (db.query(EmployeeIdDocument).filter(EmployeeIdDocument.employee_id == employee_id)
            .order_by(EmployeeIdDocument.superseded, EmployeeIdDocument.expiry_date.is_(None), EmployeeIdDocument.expiry_date).all())
    return {"documents": [svc.doc_view(d, current_user) for d in rows if not d.superseded],
            "history": [svc.doc_view(d, current_user) for d in rows if d.superseded]}


@router.post("/documents/{doc_id}/file")
async def attach(doc_id: int, request: Request, file: UploadFile = File(...), db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    d = _doc(db, current_user, doc_id, request)
    svc.attach(db, current_user, d, file.filename or "document", await file.read(svc.MAX_FILE + 1))
    log_action(db, "vault_file_attached", current_user.id, {"kind": d.kind}, request=request,
               resource_type="employee", resource_id=d.employee_id)
    return svc.doc_view(d, current_user)


@router.post("/documents/{doc_id}/verify")
def verify(doc_id: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    d = _doc(db, current_user, doc_id, request)
    svc.verify(db, current_user, d)
    log_action(db, "vault_document_verified", current_user.id, {"kind": d.kind}, request=request,
               resource_type="employee", resource_id=d.employee_id)
    return svc.doc_view(d, current_user)


@router.post("/documents/{doc_id}/reject")
def reject(doc_id: int, payload: ReasonIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_admin)):
    d = _doc(db, current_user, doc_id, request)
    svc.reject(db, current_user, d, payload.reason or payload.note)
    log_action(db, "vault_document_rejected", current_user.id, {"kind": d.kind, "reason": d.reject_reason},
               request=request, resource_type="employee", resource_id=d.employee_id)
    return svc.doc_view(d, current_user)


@router.put("/documents/{doc_id}/share")
def share(doc_id: int, payload: ShareIn, request: Request, db: Session = Depends(get_db),
          current_user: Employee = Depends(require_admin)):
    d = _doc(db, current_user, doc_id, request)
    svc.share(db, current_user, d, payload.manager_ids)
    log_action(db, "vault_document_shared", current_user.id, {"kind": d.kind, "with": d.shared_with or []},
               request=request, resource_type="employee", resource_id=d.employee_id)
    return svc.doc_view(d, current_user)


@router.put("/documents/{doc_id}/restricted")
def mark_restricted(doc_id: int, payload: RestrictedIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_admin)):
    d = _doc(db, current_user, doc_id, request)
    svc.set_restricted(db, current_user, d, payload.restricted)
    log_action(db, "vault_document_restricted", current_user.id, {"kind": d.kind, "restricted": d.restricted},
               request=request, resource_type="employee", resource_id=d.employee_id)
    return svc.doc_view(d, current_user)


# ─────────────────────────────────────────────────────────────── policies

def _policy(db: Session, user: Employee, policy_id: int) -> HRPolicy:
    p = db.get(HRPolicy, policy_id)
    if p is None or (user.role != "admin" and (not p.is_active or p.published_at is None
                                               or not svc._audience_ok(db, p, user))):
        raise HTTPException(404, "Policy not found")
    return p


@router.get("/policies/mine")
def my_policies(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    rows = db.query(HRPolicy).filter(HRPolicy.is_active == True, HRPolicy.published_at.isnot(None)).all()  # noqa: E712
    views = [svc.policy_view(db, p, current_user, full=False) for p in rows if svc._audience_ok(db, p, current_user)]
    return {"to_read": [v for v in views if v["needs_ack"]], "read": [v for v in views if not v["needs_ack"]]}


@router.get("/policies/{policy_id}")
def get_policy(policy_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.policy_view(db, _policy(db, current_user, policy_id), current_user)


@router.post("/policies/{policy_id}/ack")
def ack(policy_id: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    p = _policy(db, current_user, policy_id)
    svc.acknowledge(db, current_user, p, request.client.host if request.client else None,
                    request.headers.get("user-agent"))
    log_action(db, "policy_acknowledged", current_user.id, {"policy": p.policy_name, "version": p.version},
               request=request, resource_type="hr_policy", resource_id=p.id)
    return svc.policy_view(db, p, current_user)


@router.get("/policies/{policy_id}/file")
def policy_file(policy_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    p = _policy(db, current_user, policy_id)
    if not p.file_stored:
        raise HTTPException(404, "No PDF for this policy")
    return filestore.send(svc.path(p.file_stored), media_type="application/pdf", filename=p.file_name or "policy.pdf")


@router.post("/policies/{policy_id}/file")
async def policy_upload(policy_id: int, request: Request, file: UploadFile = File(...), db: Session = Depends(get_db),
                        current_user: Employee = Depends(require_admin)):
    p = _policy(db, current_user, policy_id)
    f = svc.store(f"policy{p.id}", file.filename or "policy.pdf", await file.read(svc.MAX_FILE + 1), pdf_only=True)
    p.file_stored, p.file_name = f["stored"], f["name"]
    db.commit()
    if p.published_at is not None and p.is_active:
        svc.republish(db, current_user, p)                                   # 39 BUG-08
    log_action(db, "policy_file_added", current_user.id, {"policy": p.policy_name}, request=request,
               resource_type="hr_policy", resource_id=p.id)
    return svc.policy_view(db, p, current_user)


@router.post("/policies/{policy_id}/publish")
def publish(policy_id: int, payload: PublishIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_admin)):
    p = _policy(db, current_user, policy_id)
    svc.publish(db, current_user, p, payload.require_ack, payload.audience)
    log_action(db, "policy_published", current_user.id,
               {"policy": p.policy_name, "version": p.version, "require_ack": p.require_ack, "audience": p.audience},
               request=request, resource_type="hr_policy", resource_id=p.id)
    return {**svc.policy_view(db, p, current_user), "status": svc.status(db, p)}


@router.get("/policies/{policy_id}/status")
def policy_status(policy_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.status(db, _policy(db, current_user, policy_id))


@router.post("/policies/{policy_id}/remind")
def remind(policy_id: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    p = _policy(db, current_user, policy_id)
    n = svc.remind(db, current_user, p)
    log_action(db, "policy_reminder_sent", current_user.id, {"policy": p.policy_name, "people": n}, request=request,
               resource_type="hr_policy", resource_id=p.id)
    return {"reminded": n, **svc.status(db, p)}
