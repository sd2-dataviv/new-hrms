"""Roadmap 28 R: e-sign for any document. HR: /agreements; the signed-in signer: /agreements/mine;
someone outside the app: /public/sign/{token} (a code to their phone or email first)."""
from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_permission
from app.core.langs import Lang
from app.core.permissions import DOCUMENT_MANAGE
from app.core.rate_limit import client_key, limiter
from app.models.employee import Employee
from app.models.esign import KIND_LABELS, KINDS, OPEN, STATUSES, SignRequest, SignSigner, SignTemplate
from app.services import esign as svc
from app.services.audit_service import log_action
from app.services.esign_templates import AUTO_FIELDS, LEGAL_NOTES, STARTERS

router = APIRouter(prefix="/agreements", tags=["Agreements (e-sign)"])
public = APIRouter(prefix="/public/sign", tags=["Sign links"])
hr = require_permission(DOCUMENT_MANAGE)
NO_STORE = {"Cache-Control": "no-store, private"}


class SignerIn(BaseModel):
    party: Literal["employee", "candidate", "payee", "outside"] = "outside"
    role: Literal["signer", "company", "copy"] = "signer"
    employee_id: Optional[int] = None
    candidate_id: Optional[int] = None
    payee_id: Optional[int] = None
    name: Optional[str] = Field(None, max_length=120)
    phone: Optional[str] = Field(None, max_length=20)
    email: Optional[str] = Field(None, max_length=120)
    language: Optional[Lang] = None
    boxes: list[dict] = Field(default_factory=list, max_length=20)


class RequestIn(BaseModel):
    title: Optional[str] = Field(None, max_length=200)
    kind: Optional[Literal[KINDS]] = None
    template_id: Optional[int] = None
    starter: Optional[str] = Field(None, max_length=40)
    html: Optional[str] = Field(None, max_length=200_000)
    entity_id: Optional[int] = None
    fields: Optional[dict[str, str]] = None
    signers: Optional[list[SignerIn]] = Field(None, max_length=20)
    order: Optional[Literal["sequential", "parallel"]] = None
    expires_in_days: Optional[int] = Field(None, ge=1, le=90)
    message: Optional[str] = Field(None, max_length=500)
    signer_download: Optional[bool] = None


class ManyIn(BaseModel):
    title: Optional[str] = Field(None, max_length=200)
    kind: Optional[Literal[KINDS]] = None
    template_id: Optional[int] = None
    starter: Optional[str] = Field(None, max_length=40)
    entity_id: Optional[int] = None
    fields: Optional[dict[str, str]] = None
    employee_ids: Optional[list[int]] = Field(None, max_length=svc.MAX_MANY)
    department: Optional[str] = Field(None, max_length=100)
    location_id: Optional[int] = None
    company_signer_id: Optional[int] = None
    order: Optional[Literal["sequential", "parallel"]] = None
    expires_in_days: Optional[int] = Field(None, ge=1, le=90)
    message: Optional[str] = Field(None, max_length=500)
    signer_download: Optional[bool] = None


class TemplateIn(BaseModel):
    name: Optional[str] = Field(None, max_length=150)
    kind: Optional[Literal[KINDS]] = None
    html: Optional[str] = Field(None, max_length=200_000)
    entity_id: Optional[int] = None
    starter: Optional[str] = Field(None, max_length=40)
    is_active: Optional[bool] = None
    signer_fields: Optional[list[dict]] = Field(None, max_length=30)      # Phase 5: filled in by the signer


class ReasonIn(BaseModel):
    reason: Optional[str] = Field(None, max_length=500)


class CodeIn(BaseModel):
    code: str = Field(..., min_length=4, max_length=10)


class SignIn(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    drawing: str = Field(..., min_length=20, max_length=420_000)
    agree: bool = False
    answers: dict = Field(default_factory=dict, max_length=30)            # Phase 5: the form's questions


def _base(request: Request) -> str:
    from app.services import candidates
    return candidates.public_base(request.headers.get("origin") or str(request.base_url))


def _outside_scope(db: Session, s) -> list[int]:
    """Requests a scoped HR Head may not see: someone outside their entities signs as the person."""
    return [i for (i,) in db.query(SignSigner.request_id).execution_options(skip_scope=True).filter(
        SignSigner.employee_id.isnot(None), SignSigner.role == "signer",
        SignSigner.employee_id.notin_(sorted(s.employee_ids) or [-1])).distinct()]


def _scoped(db: Session, q):
    """A scoped HR Head: their entities' requests only (no entity = the default entity's)."""
    from app.services import org_scope
    s = org_scope.current(db)
    if s is None:
        return q
    d = org_scope.default_entity(db)
    cond = SignRequest.entity_id.in_(sorted(s.entity_ids) or [-1])
    if d is not None and d.id in s.entity_ids:
        cond = or_(cond, SignRequest.entity_id.is_(None))
    outside = _outside_scope(db, s)
    q = q.filter(cond)
    return q.filter(SignRequest.id.notin_(outside)) if outside else q


def _req(db: Session, rid: int) -> SignRequest:
    r = db.get(SignRequest, rid)
    if r is None or _scoped(db, db.query(SignRequest.id).filter(SignRequest.id == rid)).first() is None:
        raise HTTPException(404, "Request not found")
    return r


def _of_hidden_exits(db: Session, user: Employee) -> set[int]:
    """§80: the separation checklists of exits restricted to other HR (§78 C)."""
    from app.services import exit_extras
    return exit_extras.hidden_sign_requests(db, user)


def _req_for(db: Session, rid: int, user: Employee) -> SignRequest:
    if user.role == "admin" and rid in _of_hidden_exits(db, user):
        raise HTTPException(404, "Request not found")
    return _req(db, rid)


def _signer_of(r: SignRequest, sid: int) -> SignSigner:
    s = next((x for x in r.signers if x.id == sid), None)
    if s is None:
        raise HTTPException(404, "Signer not found")
    return s


def _png(png: bytes) -> Response:
    return Response(png, media_type="image/png", headers={**NO_STORE, "Content-Disposition": "inline"})


def _pdf(data: bytes, name: str) -> Response:
    safe = "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in name)[:120]
    return Response(data, media_type="application/pdf",
                    headers={**NO_STORE, "Content-Disposition": f'attachment; filename="{safe}"'})


def _agreed(p: SignIn) -> bytes:
    if not p.agree:
        raise svc._err("agree", "Tick that you have read the document and agree")
    from app.services import candidates
    return candidates.drawing_bytes(p.drawing)


# ─────────────────────────────────────────────────────────────── HR: meta and templates

@router.get("/meta")
def meta(db: Session = Depends(get_db), _: Employee = Depends(get_current_user)):
    return {"kinds": [{"kind": k, "label": KIND_LABELS[k]} for k in KINDS], "statuses": list(STATUSES),
            "starters": svc.starters(), "auto_fields": AUTO_FIELDS, "legal_notes": LEGAL_NOTES,
            "max_pages": svc.MAX_PAGES, "max_many": svc.MAX_MANY}


@router.get("/starters/{key}")
def starter(key: str, _: Employee = Depends(hr)):
    st = STARTERS.get(key)
    if st is None:
        raise HTTPException(404, "Starter template not found")
    return {"key": key, "name": st["name"], "kind": st["kind"], "html": st["html"].strip(),
            "fields": svc.fields_in(st["html"]), "spots": svc.spots_in(st["html"])}


@router.get("/templates")
def templates(active: Optional[bool] = None, db: Session = Depends(get_db), _: Employee = Depends(hr)):
    q = db.query(SignTemplate)
    if active is not None:
        q = q.filter(SignTemplate.is_active == active)
    return [svc.template_view(t) for t in q.order_by(SignTemplate.name)]


@router.post("/templates", status_code=201)
def new_template(payload: TemplateIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(hr)):
    d = payload.model_dump()
    if d.get("starter") and not d.get("html"):
        st = STARTERS.get(d["starter"])
        if st is None:
            raise HTTPException(404, "Starter template not found")
        d.update(html=st["html"].strip(), name=d.get("name") or st["name"], kind=d.get("kind") or st["kind"])
    t = svc.save_template(db, current_user, d)
    log_action(db, "sign_template_created", current_user.id, {"template_id": t.id, "name": t.name},
               request=request, resource_type="sign_template", resource_id=t.id)
    return svc.template_view(t)


@router.put("/templates/{tid}")
def edit_template(tid: int, payload: TemplateIn, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(hr)):
    t = db.get(SignTemplate, tid)
    if t is None:
        raise HTTPException(404, "Template not found")
    t = svc.save_template(db, current_user, payload.model_dump(exclude_unset=True), t)
    log_action(db, "sign_template_changed", current_user.id, {"template_id": t.id, "version": t.version},
               request=request, resource_type="sign_template", resource_id=t.id)
    return svc.template_view(t)


# ─────────────────────────────────────────────────────────────── HR: requests

@router.get("")
def list_requests(request: Request, status: Optional[str] = None, kind: Optional[str] = None,
                  q: Optional[str] = Query(None, max_length=60),
                  batch: Optional[str] = None, employee_id: Optional[int] = None, candidate_id: Optional[int] = None,
                  payee_id: Optional[int] = None, limit: int = Query(200, ge=1, le=500),
                  db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    base = db.query(SignRequest)
    if current_user.role == "admin":
        hr(request=request, current_user=current_user, db=db)          # HR with the documents permission
        base = _scoped(db, base)
        hidden = _of_hidden_exits(db, current_user)
        if hidden:
            base = base.filter(SignRequest.id.notin_(hidden))
    else:
        if current_user.role != "manager":
            raise HTTPException(403, "HR and managers only")
        team = db.query(Employee.id).filter(Employee.reporting_manager_id == current_user.id)
        base = base.filter(SignRequest.signers.any(SignSigner.employee_id.in_(team)))
    if status == "open":
        base = base.filter(SignRequest.status.in_(OPEN))
    elif status:
        base = base.filter(SignRequest.status == status)
    if kind:
        base = base.filter(SignRequest.kind == kind)
    if batch:
        base = base.filter(SignRequest.batch == batch)
    for col, val in ((SignSigner.employee_id, employee_id), (SignSigner.candidate_id, candidate_id),
                     (SignSigner.payee_id, payee_id)):
        if val:
            base = base.filter(SignRequest.signers.any(col == val))
    if q:
        like = f"%{q.strip()}%"
        base = base.filter(or_(SignRequest.title.ilike(like), SignRequest.signers.any(SignSigner.name.ilike(like))))
    rows = base.order_by(SignRequest.id.desc()).limit(limit).all()
    counts = {s: 0 for s in STATUSES}
    if current_user.role == "admin":
        cq = _scoped(db, db.query(SignRequest.status, func.count(SignRequest.id)))
        hidden_ids = _of_hidden_exits(db, current_user)           # §80: restricted exits' checklists aren't counted
        if hidden_ids:
            cq = cq.filter(SignRequest.id.notin_(hidden_ids))
        for st, n in cq.group_by(SignRequest.status):
            counts[st] = n
    return {"items": [svc.view(r) for r in rows], "counts": counts}


@router.post("", status_code=201)
def create(payload: RequestIn, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(hr)):
    d = payload.model_dump()
    if d.get("signers") is not None:
        d["signers"] = [s for s in d["signers"]]
    r = svc.create(db, current_user, d)
    log_action(db, "sign_request_created", current_user.id, {"request_id": r.id, "title": r.title},
               request=request, resource_type="sign_request", resource_id=r.id)
    return svc.view(r, True)


@router.post("/pdf", status_code=201)
async def create_from_pdf(request: Request, file: UploadFile = File(...), title: Optional[str] = Form(None),
                          kind: Optional[str] = Form("other"), entity_id: Optional[int] = Form(None),
                          db: Session = Depends(get_db), current_user: Employee = Depends(hr)):
    data = await file.read(svc.MAX_PDF + 1)
    r = svc.upload_pdf(db, current_user, file.filename or "document.pdf", data,
                       {"title": title, "kind": kind or "other", "entity_id": entity_id})
    log_action(db, "sign_request_created", current_user.id, {"request_id": r.id, "pdf": r.original_name},
               request=request, resource_type="sign_request", resource_id=r.id)
    return svc.view(r, True)


@router.post("/send-many")
def send_many(payload: ManyIn, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(hr)):
    out = svc.send_many(db, current_user, payload.model_dump(), _base(request))
    log_action(db, "sign_requests_sent_many", current_user.id, {"batch": out["batch"], "sent": out["sent"],
                                                                 "failed": len(out["failed"])},
               request=request, resource_type="sign_request")
    return out


@router.post("/check")
async def check(file: UploadFile = File(...), db: Session = Depends(get_db), _: Employee = Depends(hr)):
    """Is this a PDF we sealed (an offer, an appointment letter or an agreement), and is it unchanged?"""
    from starlette.concurrency import run_in_threadpool

    from app.services import pdf_seal
    data = await file.read(20_000_001)
    if not data or len(data) > 20_000_000:
        raise HTTPException(400, "A PDF (up to 20 MB)")
    return await run_in_threadpool(pdf_seal.check, db, data)


@router.get("/{rid}")
def get_request(rid: int, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(get_current_user)):
    if current_user.role == "admin":
        hr(request=request, current_user=current_user, db=db)
    r = _req_for(db, rid, current_user)
    if current_user.role != "admin":
        team = {e for e, in db.query(Employee.id).filter(Employee.reporting_manager_id == current_user.id)}
        if current_user.role != "manager" or not any(s.employee_id in team for s in r.signers):
            raise HTTPException(403, "HR and the signer's manager only")
        return svc.view(r)
    return svc.view(r, True)


@router.put("/{rid}")
def update(rid: int, payload: RequestIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(hr)):
    changes = payload.model_dump(exclude_unset=True)
    r = svc.update(db, current_user, _req(db, rid), changes)
    log_action(db, "sign_request_changed", current_user.id, {"request_id": r.id, "fields": sorted(changes)},
               request=request, resource_type="sign_request", resource_id=r.id)
    return svc.view(r, True)


@router.delete("/{rid}", status_code=204)
def delete_draft(rid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(hr)):
    r = _req(db, rid)
    if r.status != "draft":
        raise HTTPException(409, "Only a draft can be deleted: cancel a sent request instead")
    db.delete(r)
    db.commit()
    log_action(db, "sign_request_deleted", current_user.id, {"request_id": rid}, request=request,
               resource_type="sign_request", resource_id=rid)


@router.post("/{rid}/estamp")
async def estamp(rid: int, request: Request, file: UploadFile = File(...), db: Session = Depends(get_db),
                 current_user: Employee = Depends(hr)):
    data = await file.read(svc.MAX_PDF + 1)
    r = svc.set_estamp(db, _req(db, rid), data)
    log_action(db, "sign_estamp_added", current_user.id, {"request_id": rid, "file": (file.filename or "")[:100]},
               request=request, resource_type="sign_request", resource_id=rid)
    return svc.view(r, True)


@router.delete("/{rid}/estamp")
def no_estamp(rid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(hr)):
    r = svc.set_estamp(db, _req(db, rid), None)
    log_action(db, "sign_estamp_removed", current_user.id, {"request_id": rid}, request=request,
               resource_type="sign_request", resource_id=rid)
    return svc.view(r, True)


def _hr_pdf(db: Session, r: SignRequest) -> bytes:
    return svc.preview_pdf(db, r) if r.status == "draft" else svc.doc_pdf(r)


@router.get("/{rid}/pages")
def pages(rid: int, db: Session = Depends(get_db), _: Employee = Depends(hr)):
    from app.services import letter_view
    r = _req(db, rid)
    pdf = _hr_pdf(db, r)
    return {"pages": letter_view.pdf_page_count(pdf), "estamp_pages": svc._estamp_pages(r)}


@router.get("/{rid}/pages/{page}")
def page(rid: int, page: int, db: Session = Depends(get_db), current_user: Employee = Depends(hr)):
    r = _req(db, rid)
    mark = f"{'Preview' if r.status == 'draft' else r.number} | {current_user.name} | {datetime.utcnow():%d %b %Y %H:%M} UTC"
    return _png(svc.page_png(_hr_pdf(db, r), page, mark))


@router.post("/{rid}/send")
def send(rid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(hr)):
    r = svc.send(db, current_user, _req(db, rid), _base(request))
    log_action(db, "sign_request_sent", current_user.id, {"request_id": r.id, "signers": len(r.signers)},
               request=request, resource_type="sign_request", resource_id=r.id)
    return svc.view(r, True)


@router.post("/{rid}/remind")
def remind(rid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(hr)):
    n = svc.remind(db, current_user, _req(db, rid), _base(request))
    log_action(db, "sign_request_reminded", current_user.id, {"request_id": rid, "people": n}, request=request,
               resource_type="sign_request", resource_id=rid)
    return {"reminded": n}


@router.post("/{rid}/cancel")
def cancel(rid: int, payload: ReasonIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(hr)):
    r = svc.cancel(db, current_user, _req(db, rid), payload.reason or "")
    log_action(db, "sign_request_cancelled", current_user.id, {"request_id": rid, "reason": r.cancel_reason},
               request=request, resource_type="sign_request", resource_id=rid)
    return svc.view(r, True)


@router.post("/{rid}/signers/{sid}/replace")
def replace(rid: int, sid: int, payload: SignerIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(hr)):
    r = _req(db, rid)
    new = svc.replace_signer(db, current_user, r, _signer_of(r, sid), payload.model_dump(), _base(request))
    log_action(db, "sign_signer_replaced", current_user.id, {"request_id": rid, "old": sid, "new": new.id},
               request=request, resource_type="sign_request", resource_id=rid)
    db.refresh(r)
    return svc.view(r, True)


@router.post("/{rid}/signers/{sid}/resend")
def resend(rid: int, sid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(hr)):
    r = _req(db, rid)
    svc.resend(db, current_user, r, _signer_of(r, sid), _base(request))
    log_action(db, "sign_link_resent", current_user.id, {"request_id": rid, "signer_id": sid}, request=request,
               resource_type="sign_request", resource_id=rid)
    return {"ok": True}


def _open_file(db: Session, rid: int, user: Employee, request: Request) -> SignRequest:
    """Phase 5: a joiner's restricted form opens only for HR who see restricted documents."""
    from app.services import field_security, vault
    r = _req_for(db, rid, user)
    if r.restricted and not field_security.sees_restricted(user):
        vault.refuse_restricted(db, user, {"kind": "signed_form", "sign_request_id": r.id}, request)
    return r


@router.get("/{rid}/document")
def document(rid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(hr)):
    r = _open_file(db, rid, current_user, request)
    log_action(db, "sign_document_downloaded", current_user.id, {"request_id": rid}, request=request,
               resource_type="sign_request", resource_id=rid)
    return _pdf(_hr_pdf(db, r), f"{r.number}-{r.title}.pdf")


@router.get("/{rid}/final")
def final(rid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(hr)):
    r = _open_file(db, rid, current_user, request)
    data = svc.final_pdf(r)
    log_action(db, "sign_final_downloaded", current_user.id, {"request_id": rid}, request=request,
               resource_type="sign_request", resource_id=rid)
    return _pdf(data, f"{r.number}-{r.title}-signed.pdf")


# ─────────────────────────────────────────────────────────────── the signed-in signer

def _mine(db: Session, sid: int, user: Employee) -> SignSigner:
    s = db.get(SignSigner, sid)
    if s is None or s.employee_id != user.id or s.status == "replaced" or s.request.status == "draft":
        raise HTTPException(404, "Not found")
    return s


def _asked(s: SignSigner, answers: bool = True) -> dict:
    """Phase 5: the fields this signer fills in (and, signed in, what they wrote; a link shows no answers)."""
    mine = svc.answerer(s.request) is s
    return {"signer_fields": (s.request.signer_fields or []) if mine else [],
            "answers": (s.answers or {}) if mine and answers else {}}


def _mine_view(s: SignSigner) -> dict:
    r = s.request
    return {"signer_id": s.id, "role": s.role, "status": s.status, "can_sign": svc.can_sign(r, s),
            "signed_at": s.signed_at.isoformat() if s.signed_at else None,
            "request": svc.view(r), "can_download": r.status == "completed" and r.signer_download,
            "message": r.message, **_asked(s)}


@router.get("/mine/list")
def mine(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    rows = (db.query(SignSigner).join(SignRequest).filter(SignSigner.employee_id == current_user.id,
                                                          SignSigner.status != "replaced",
                                                          SignRequest.status != "draft")
            .order_by(SignRequest.id.desc()).limit(200).all())
    for s in rows:
        svc._expire_if_due(db, s.request)
    items = [_mine_view(s) for s in rows]
    return {"to_sign": [i for i in items if i["can_sign"]], "others": [i for i in items if not i["can_sign"]]}


@router.get("/mine/{sid}")
def mine_one(sid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    from app.services import letter_view
    s = _mine(db, sid, current_user)
    return {**_mine_view(s), "pages": letter_view.pdf_page_count(svc.doc_pdf(s.request))}


@router.get("/mine/{sid}/pages/{page}")
def mine_page(sid: int, page: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    s = _mine(db, sid, current_user)
    return _png(svc.page_png(svc.doc_pdf(s.request), page, svc.view_mark(s)))


@router.post("/mine/{sid}/sign")
def mine_sign(sid: int, payload: SignIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    s = _mine(db, sid, current_user)
    drawing = _agreed(payload)
    r = svc.sign(db, s.request, s, payload.full_name, drawing, ip=client_key(request),
                 agent=request.headers.get("user-agent"), verified_by="sign_in", verified_at=datetime.utcnow(),
                 base=_base(request), answers=payload.answers)
    return {"status": r.status}


@router.post("/mine/{sid}/decline")
def mine_decline(sid: int, payload: ReasonIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(get_current_user)):
    s = _mine(db, sid, current_user)
    r = svc.decline(db, s.request, s, payload.reason or "", ip=client_key(request),
                    agent=request.headers.get("user-agent"))
    return {"status": r.status}


@router.get("/mine/{sid}/final")
def mine_final(sid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    s = _mine(db, sid, current_user)
    if not s.request.signer_download:
        raise HTTPException(403, "The sender keeps the signed copy: ask HR for it")
    return _pdf(svc.final_pdf(s.request), f"{s.request.number}-{s.request.title}-signed.pdf")


# ─────────────────────────────────────────────────────────────── someone outside the app (no login)

def _public_view(db: Session, l) -> dict:
    s, r = l.signer, l.signer.request
    return {"first_name": s.name.split(" ")[0], "company": svc._company_name(db, r), "title": r.title,
            "kind": r.kind, "kind_label": KIND_LABELS.get(r.kind, r.kind), "status": r.status, "role": s.role,
            "signer_status": s.status, "language": s.language, "can_sign": svc.can_sign(r, s),
            "can_download": r.status == "completed" and r.signer_download, "signer_download": r.signer_download,
            "expires_at": r.expires_at.isoformat() if r.expires_at else None, "message": r.message,
            "code_to": svc.mask(s.phone) if s.phone else svc.mask_email(s.email), **_asked(s, answers=False)}


@public.get("/{token}")
@limiter.limit("60/minute")
def public_get(token: str, request: Request, db: Session = Depends(get_db)):
    return _public_view(db, svc.link(db, token))


@public.post("/{token}/otp")
@limiter.limit("10/minute")
def public_otp(token: str, request: Request, db: Session = Depends(get_db)):
    return svc.send_otp(db, svc.link(db, token))


@public.post("/{token}/verify")
@limiter.limit("20/minute")
def public_verify(token: str, payload: CodeIn, request: Request, db: Session = Depends(get_db)):
    l = svc.link(db, token)
    return {"session": svc.verify_otp(db, l, payload.code, client_key(request), request.headers.get("user-agent"))}


@public.get("/{token}/document")
@limiter.limit("60/minute")
def public_document(token: str, request: Request, x_link_session: Optional[str] = Header(None),
                    db: Session = Depends(get_db)):
    from app.services import letter_view
    l = svc.link(db, token)
    svc.check_session(l, x_link_session)
    r = l.signer.request
    return {**_public_view(db, l), "pages": letter_view.pdf_page_count(svc.doc_pdf(r)),
            "signers": [{"name": s.name, "role": s.role, "status": s.status} for s in svc.signing(r)]}


@public.get("/{token}/pages/{page}")
@limiter.limit("120/minute")
def public_page(token: str, page: int, request: Request, x_link_session: Optional[str] = Header(None),
                db: Session = Depends(get_db)):
    l = svc.link(db, token)
    svc.check_session(l, x_link_session)
    return _png(svc.page_png(svc.doc_pdf(l.signer.request), page, svc.view_mark(l.signer)))


@public.post("/{token}/sign")
@limiter.limit("20/minute")
def public_sign(token: str, payload: SignIn, request: Request, x_link_session: Optional[str] = Header(None),
                db: Session = Depends(get_db)):
    l = svc.link(db, token)
    svc.check_session(l, x_link_session)
    drawing = _agreed(payload)
    s = l.signer
    r = svc.sign(db, s.request, s, payload.full_name, drawing, ip=client_key(request),
                 agent=request.headers.get("user-agent"),
                 verified_by="code_email" if l.otp_channel == "email" else "code_phone", verified_at=l.verified_at,
                 base=_base(request), answers=payload.answers)
    return {"status": r.status}


@public.post("/{token}/decline")
@limiter.limit("20/minute")
def public_decline(token: str, payload: ReasonIn, request: Request, x_link_session: Optional[str] = Header(None),
                   db: Session = Depends(get_db)):
    l = svc.link(db, token)
    svc.check_session(l, x_link_session)
    r = svc.decline(db, l.signer.request, l.signer, payload.reason or "", ip=client_key(request),
                    agent=request.headers.get("user-agent"))
    return {"status": r.status}


@public.get("/{token}/final")
@limiter.limit("20/minute")
def public_final(token: str, request: Request, x_link_session: Optional[str] = Header(None),
                 db: Session = Depends(get_db)):
    l = svc.link(db, token)
    svc.check_session(l, x_link_session)
    r = l.signer.request
    if not r.signer_download:
        raise HTTPException(403, "The sender keeps the signed copy: please ask them for it")
    return _pdf(svc.final_pdf(r), f"{r.number}-{r.title}-signed.pdf")
