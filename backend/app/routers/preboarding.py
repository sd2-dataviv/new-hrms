"""
Phase 11 C: pre-boarding.

  The candidate (no login; the pre-boarding link, a code to the phone like the offer):
  GET  /public/join/{token}                       hello + sections and their state (+ the code step)
  POST /public/join/{token}/otp, /verify          as for the offer
  GET  /public/join/{token}/form                  (X-Link-Session) what they filled in, files, what is missing,
                                                  the documents owed with due dates and form sign links (Phase 5)
  PUT  /public/join/{token}/sections/{key}        {data}  -> checked; 422 per field
  POST /public/join/{token}/files                 multipart kind, slot (faces 1-3), file
  DELETE /public/join/{token}/files/{id}
  POST /public/join/{token}/submit                everything there -> HR checks it
  GET  /public/join/{token}/appointment           the appointment letter, once HR sent it
  POST /public/join/{token}/appointment/accept    {full_name}
  GET  /public/join/{token}/policies/{id}/file    §77: a policy's PDF; POST .../policies/{id}/ack  "I accept"

  HR:
  GET  /candidates/{id}/preboarding               all of it (bank / ID numbers masked), files, readiness
  POST /candidates/{id}/preboarding/link          (re)send the link
  POST /candidates/{id}/preboarding/sections/{key}/verify | /return {note}
  GET  /candidates/{id}/files/{file_id}           a document or photo (a restricted one: HR with the switch)
  POST /candidates/{id}/documents/{key}/waive     {reason}  an owed document not needed (Phase 5)
  GET/POST /candidates/{id}/welcome               the all-staff welcome notice: the draft; send it once (Phase 5)
  PUT  /candidates/{id}/bgv                       {status, note, override, risk_owner_id, support_note}
  POST/GET /candidates/{id}/bgv/file              the document behind an override
  POST /candidates/{id}/appointment               {signatory_id} the letter, for the company's signatory to sign
  POST /candidates/{id}/appointment/send          signed: to the candidate, who signs it in the link
  POST /candidates/{id}/appointment/countersign
  GET/PUT /preboarding/settings                   sections on / off, documents per region, minimum age
"""
import os
import secrets
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.core.rate_limit import client_key, limiter
from app.models.candidate import Candidate
from app.models.employee import Employee
from app.models.preboarding import BGV_STATES, DOC_KINDS, SECTIONS, CandidateFile
from app.services import candidates as cand_svc
from app.services import preboarding as svc
from app.services.audit_service import log_action
from app.services import filestore                    # 28 O: files decrypted when sent

router = APIRouter(tags=["Pre-boarding"])
public = APIRouter(prefix="/public/join", tags=["Candidate links"])


class SectionIn(BaseModel):
    data: dict = {}


class NoteIn(BaseModel):
    note: str = Field("", max_length=300)


class WaiveIn(BaseModel):
    reason: str = Field(..., max_length=300)


class BgvIn(BaseModel):
    status: Literal[BGV_STATES]
    note: Optional[str] = Field(None, max_length=500)
    override: Optional[str] = Field(None, max_length=300)
    risk_owner_id: Optional[int] = None
    support_note: Optional[str] = Field(None, max_length=500)


class NameIn(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    drawing: str = Field(..., min_length=20, max_length=420_000)     # 28 O: drawn on the screen


class CodeIn(BaseModel):
    code: str = Field(..., min_length=4, max_length=10)


class SettingsIn(BaseModel):
    sections: Optional[dict[str, bool]] = None
    documents: Optional[dict[str, list[str]]] = None
    min_age: Optional[int] = Field(None, ge=14, le=21)
    policies: Optional[bool] = None                 # §77: policies to accept on the join link


def _mask(v: Optional[str], keep: int = 4) -> Optional[str]:
    if not v:
        return v
    s = str(v)
    return "•" * max(len(s) - keep, 0) + s[-keep:]


def _file_view(f: CandidateFile, public_view: bool = False, viewer: Employee | None = None) -> dict:
    from app.services import vault
    out = {"id": f.id, "kind": f.kind, "slot": f.slot, "name": f.name, "size": f.size, "content_type": f.content_type,
           "created_at": f.created_at.isoformat() if f.created_at else None,
           "restricted": bool(f.restricted), "hidden": viewer is not None and vault.blocked(viewer, f)}   # Phase 5
    if f.kind == "face":
        chk = f.check or {}
        out["check"] = {"ok": chk.get("ok"), "reason": chk.get("reason")}
        if not public_view:
            out["check"].update(score=chk.get("score"), liveness=chk.get("liveness"), matches=chk.get("matches"))
    return out


def _form(db: Session, c: Candidate, masked: bool, viewer: Employee | None = None) -> dict:
    pb = svc.get(db, c)
    data = {k: dict(v) if isinstance(v, dict) else v for k, v in (pb.data or {}).items()}
    if masked:
        if "bank" in data:
            for k in ("account_number", "account_number_again", "iban"):
                if data["bank"].get(k):
                    data["bank"][k] = _mask(data["bank"][k])
        if "ids" in data:
            for k in ("pan", "passport_no", "national_id", "uan"):
                if data["ids"].get(k):
                    data["ids"][k] = _mask(data["ids"][k])
    else:                                               # the candidate sees their own, minus the second copy
        if "bank" in data:
            data["bank"].pop("account_number_again", None)
    fs = svc.files(db, c)
    a = svc.appointment(c)
    from app.services import joiner_documents, joiner_policies, signer_forms
    owed = joiner_documents.rows(db, c)                 # Phase 5: the documents owed, each with its due date
    base = cand_svc.public_base(None)
    documents = [{**joiner_documents.view(r, viewer, public=not masked),
                  **({"sign_link": signer_forms.link_for(db, r, base)} if r.sign_request_id and not masked else {})}
                 for r in owed]
    return {"sections": {k: {**svc._state(pb, k), "label": svc.LABELS[k]} for k in svc.enabled(db, c)},
            "documents": documents, "schedule": [] if masked else _schedule(db, c),
            "data": data, "files": [_file_view(f, public_view=not masked, viewer=viewer) for f in fs],
            "required_documents": svc.required_docs(db, c), "doc_kinds": list(DOC_KINDS),
            "region": svc.region(svc.country_of(db, c)), "country": svc.country_of(db, c),
            "consent_text": svc.CONSENT_TEXT, "missing": svc.missing(db, c, pb),
            "policies": joiner_policies.for_candidate(db, c),             # §77: to accept before Day 1
            "submitted_at": pb.submitted_at.isoformat() if pb.submitted_at else None,
            "appointment": (cand_svc.offer_view if masked else cand_svc.candidate_view)(a) if a else None}


def _schedule(db: Session, c: Candidate) -> list[dict]:
    """Phase 5: the joiner's orientation meetings (who, where, when) for the join link's Your First Days."""
    from app.models.journey import Journey
    out = []
    for j in db.query(Journey).filter(Journey.candidate_id == c.id, Journey.status.in_(("active", "completed"))):
        for t in j.tasks:
            if t.type == "meeting" and t.status != "skipped":
                cfg = t.config or {}
                out.append({"title": t.title, "date": t.due_date.isoformat(), "time": cfg.get("time"),
                            "minutes": cfg.get("minutes"), "place": cfg.get("place"),
                            "host": t.assignee.name if t.assignee is not None else None, "status": t.status})
    return sorted(out, key=lambda x: (x["date"], x["time"] or ""))


def _cand(db: Session, cid: int) -> Candidate:
    c = db.get(Candidate, cid)
    if c is None:
        raise HTTPException(404, "Joiner not found")
    return c


def _base(request: Request) -> str:
    return cand_svc.public_base(request.headers.get("origin") or str(request.base_url))


# ─────────────────────────────────────────────────────────────── the candidate

def _open(db: Session, token: str, session: Optional[str]):
    l = cand_svc.link(db, token, "preboarding")
    cand_svc.check_session(db, l, session)
    c = l.candidate
    if c.status in ("hired", "dropped", "declined", "expired"):
        raise HTTPException(410, "This link is closed. Please contact HR." if c.status != "hired"
                            else "You have joined: please sign in to the HR app instead.")
    return l, c


@public.get("/{token}")
@limiter.limit("60/minute")
def hello(token: str, request: Request, db: Session = Depends(get_db)):
    l = cand_svc.link(db, token, "preboarding")
    c = l.candidate
    ent = cand_svc.entity_of(db, c)
    closed = c.status in ("hired", "dropped", "declined", "expired")
    message = None
    if closed:
        message = ("You have joined: please sign in to the HR app instead." if c.status == "hired"
                   else "This link is closed. Please contact HR.")
    return {"first_name": c.name.split(" ")[0], "company": (ent.legal_name if ent and ent.legal_name else None),
            "designation": c.designation, "joining_date": c.joining_date.isoformat(), "language": c.language,
            "status": c.status, "otp_required": cand_svc.otp_required(db), "phone": cand_svc.mask(c.phone),
            "closed": closed, "closed_message": message}


@public.post("/{token}/otp")
@limiter.limit("10/minute")
def otp(token: str, request: Request, db: Session = Depends(get_db)):
    return cand_svc.send_otp(db, cand_svc.link(db, token, "preboarding"))


@public.post("/{token}/verify")
@limiter.limit("20/minute")
def verify_code(token: str, payload: CodeIn, request: Request, db: Session = Depends(get_db)):
    return {"session": cand_svc.verify_otp(db, cand_svc.link(db, token, "preboarding"), payload.code)}


@public.get("/{token}/form")
@limiter.limit("120/minute")
def my_form(token: str, request: Request, x_link_session: Optional[str] = Header(None), db: Session = Depends(get_db)):
    l, c = _open(db, token, x_link_session)
    return _form(db, c, masked=False)


@public.get("/{token}/policies/{policy_id}/file")
@limiter.limit("60/minute")
def policy_file(token: str, policy_id: int, request: Request, x_link_session: Optional[str] = Header(None),
                db: Session = Depends(get_db)):
    """§77: a policy's PDF for the joiner."""
    from app.services import joiner_policies, vault
    l, c = _open(db, token, x_link_session)
    p = joiner_policies.policy_for(db, c, policy_id)
    if not p.file_stored:
        raise HTTPException(404, "No PDF for this policy")
    return filestore.send(vault.path(p.file_stored), media_type="application/pdf", filename=p.file_name or "policy.pdf")


@public.post("/{token}/policies/{policy_id}/ack")
@limiter.limit("30/minute")
def policy_ack(token: str, policy_id: int, request: Request, x_link_session: Optional[str] = Header(None),
               db: Session = Depends(get_db)):
    """§77: "I have read and accept this policy" before Day 1."""
    from app.services import joiner_policies
    l, c = _open(db, token, x_link_session)
    return joiner_policies.acknowledge(db, c, policy_id, ip=client_key(request))


@public.put("/{token}/sections/{key}")
@limiter.limit("60/minute")
def save(token: str, key: str, payload: SectionIn, request: Request, x_link_session: Optional[str] = Header(None),
         db: Session = Depends(get_db)):
    if key not in SECTIONS:
        raise HTTPException(404, "Unknown part")
    l, c = _open(db, token, x_link_session)
    svc.save_section(db, c, key, payload.data)
    return _form(db, c, masked=False)


@public.post("/{token}/files")
@limiter.limit("60/minute")
async def upload(token: str, request: Request, kind: str = Form(...), slot: Optional[int] = Form(None),
                 file: UploadFile = File(...), x_link_session: Optional[str] = Header(None), db: Session = Depends(get_db)):
    l, c = _open(db, token, x_link_session)
    data = await file.read(svc.MAX_FILE + 1)
    f = svc.add_file(db, c, kind, slot if kind == "face" else None, file.filename or "", data)
    return {"file": _file_view(f, public_view=True), "form": _form(db, c, masked=False)}


@public.delete("/{token}/files/{file_id}")
@limiter.limit("60/minute")
def delete_file(token: str, file_id: int, request: Request, x_link_session: Optional[str] = Header(None),
                db: Session = Depends(get_db)):
    l, c = _open(db, token, x_link_session)
    svc.remove_file(db, c, file_id)
    return _form(db, c, masked=False)


@public.post("/{token}/submit")
@limiter.limit("20/minute")
def submit(token: str, request: Request, x_link_session: Optional[str] = Header(None), db: Session = Depends(get_db)):
    l, c = _open(db, token, x_link_session)
    svc.submit(db, c)
    return _form(db, c, masked=False)


@public.get("/{token}/appointment")
@limiter.limit("60/minute")
def appointment_letter(token: str, request: Request, x_link_session: Optional[str] = Header(None),
                       db: Session = Depends(get_db)):
    l, c = _open(db, token, x_link_session)
    a = svc.appointment(c)
    if a is None:
        raise HTTPException(404, "HR has not sent your appointment letter yet")
    from app.services import letter_view                # 28 O: view-only page images
    india = cand_svc.pays_hra(db, c)
    return {"pages": letter_view.page_count(a.html), "offer": cand_svc.candidate_view(a),
            "pay": cand_svc.pay_text(a.terms, india), "pay_parts": cand_svc.pay_parts(a.terms, india)}


@public.get("/{token}/appointment/pages/{page}")
@limiter.limit("120/minute")
def appointment_page(token: str, page: int, request: Request, x_link_session: Optional[str] = Header(None),
                     db: Session = Depends(get_db)):
    from fastapi.responses import Response

    from app.services import letter_view
    l, c = _open(db, token, x_link_session)
    a = svc.appointment(c)
    if a is None:
        raise HTTPException(404, "HR has not sent your appointment letter yet")
    png = letter_view.page_png(a.html, page, cand_svc.view_mark(c))
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store, private",
                                                          "Content-Disposition": "inline"})


@public.post("/{token}/appointment/accept")
@limiter.limit("20/minute")
def appointment_accept(token: str, payload: NameIn, request: Request, x_link_session: Optional[str] = Header(None),
                       db: Session = Depends(get_db)):
    l, c = _open(db, token, x_link_session)
    a = svc.sign_appointment(db, l, payload.full_name, client_key(request), request.headers.get("user-agent"),
                             cand_svc.drawing_bytes(payload.drawing))
    return {"status": a.status}


# ─────────────────────────────────────────────────────────────── HR

@router.get("/preboarding/settings")
def get_settings(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return {**svc.settings_of(db), "all_sections": list(SECTIONS), "doc_kinds": list(DOC_KINDS)}


@router.put("/preboarding/settings")
def put_settings(payload: SettingsIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    out = svc.save_settings(db, payload.model_dump(exclude_none=True))
    log_action(db, "preboarding_settings_changed", current_user.id, out, request=request, resource_type="settings")
    return out


@router.get("/candidates/{cid}/preboarding")
def hr_view(cid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    c = _cand(db, cid)
    pb = svc.get(db, c)
    db.commit()
    out = _form(db, c, masked=True, viewer=current_user)
    draft = svc.appointment_draft(c)
    tok = cand_svc.live_token(db, c, "preboarding")
    out["link"] = f"{cand_svc.public_base(None)}/join/{tok}" if tok else None   # to show / copy again
    out.update(bgv={"status": pb.bgv_status, "note": pb.bgv_note, "override": pb.bgv_override,
                    "override_info": pb.bgv_override_info, "has_file": bool(pb.bgv_file),
                    "at": pb.bgv_at.isoformat() if pb.bgv_at else None},
               appointment_draft=cand_svc.offer_view(draft) if draft else None,
               readiness=svc.readiness(db, c, pb), status=c.status,
               ready_at=pb.ready_at.isoformat() if pb.ready_at else None)
    return out


@router.post("/candidates/{cid}/preboarding/link")
def hr_send_link(cid: int, request: Request, fresh: bool = False, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    c = _cand(db, cid)
    out = svc.send_link(db, c, _base(request), fresh=fresh)
    log_action(db, "preboarding_link_sent", current_user.id, {"candidate": c.name, "message": out["message"],
                                                              "email": out.get("email")},
               request=request, resource_type="candidate", resource_id=c.id)
    return out


@router.post("/candidates/{cid}/preboarding/sections/{key}/verify")
def hr_verify(cid: int, key: str, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_admin)):
    if key not in SECTIONS:
        raise HTTPException(404, "Unknown part")
    c = _cand(db, cid)
    svc.verify(db, c, key, current_user)
    log_action(db, "preboarding_verified", current_user.id, {"candidate": c.name, "part": key}, request=request,
               resource_type="candidate", resource_id=c.id)
    return hr_view(cid, db, current_user)


@router.post("/candidates/{cid}/preboarding/sections/{key}/return")
def hr_return(cid: int, key: str, payload: NoteIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_admin)):
    if key not in SECTIONS:
        raise HTTPException(404, "Unknown part")
    c = _cand(db, cid)
    svc.send_back(db, c, key, payload.note, current_user)
    log_action(db, "preboarding_returned", current_user.id, {"candidate": c.name, "part": key, "note": payload.note},
               request=request, resource_type="candidate", resource_id=c.id)
    return hr_view(cid, db, current_user)


@router.get("/candidates/{cid}/files/{file_id}")
def hr_file(cid: int, file_id: int, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_admin)):
    _cand(db, cid)                                          # a joiner outside the HR's sites: 404
    f = db.get(CandidateFile, file_id)
    if f is None or f.candidate_id != cid:
        raise HTTPException(404, "File not found")
    from app.services import vault
    if vault.blocked(current_user, f):                       # Phase 5: a restricted file
        vault.refuse_restricted(db, current_user, {"kind": f.kind, "candidate_id": cid, "file_id": f.id}, request)
    log_action(db, "candidate_file_viewed", current_user.id, {"candidate_id": cid, "kind": f.kind}, request=request,
               resource_type="candidate", resource_id=cid)
    return filestore.send(svc.file_path(f), media_type=f.content_type, filename=f.name)


@router.post("/candidates/{cid}/documents/{key}/waive")
def waive_document(cid: int, key: str, payload: WaiveIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    """Phase 5: an owed document is not needed for this joiner (HR's reason, audited)."""
    from app.services import joiner_documents
    c = _cand(db, cid)
    r = joiner_documents.waive(db, current_user, c, key, payload.reason, request)
    return joiner_documents.view(r, current_user)


class WelcomeIn(BaseModel):
    title: Optional[str] = Field(None, max_length=160)
    text: Optional[str] = Field(None, max_length=4000)
    audience: Optional[dict] = None
    email: bool = False
    whatsapp: bool = False


@router.get("/candidates/{cid}/welcome")
def welcome_draft(cid: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    """Phase 5: the welcome notice HR edits: title, text, the joiner's company, and whether it went already."""
    from app.services import feed
    return feed.welcome_draft(db, _cand(db, cid))


@router.post("/candidates/{cid}/welcome")
def welcome_send(cid: int, payload: WelcomeIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    from app.services import feed
    out = feed.welcome_notice(db, current_user, _cand(db, cid), payload.model_dump(), request)
    return {"post_id": out["post"].id, "reached": out["reached"], "emailed": out["emailed"],
            "whatsapp_sent": out["whatsapp_sent"]}


@router.put("/candidates/{cid}/bgv")
def hr_bgv(cid: int, payload: BgvIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_admin)):
    c = _cand(db, cid)
    if payload.status == "discrepancy" and not (payload.note or "").strip():
        raise HTTPException(422, [{"loc": ["body", "note"], "msg": "Say what the discrepancy is", "type": "missing"}])
    pb = svc.set_bgv(db, c, payload.status, payload.note, payload.override, current_user, payload.risk_owner_id,
                     payload.support_note)
    log_action(db, "bgv_updated", current_user.id,
               {"candidate": c.name, "status": payload.status, "override": pb.bgv_override,
                "risk_owner": (pb.bgv_override_info or {}).get("risk_owner")}, request=request,
               resource_type="candidate", resource_id=c.id)
    return hr_view(cid, db, current_user)


@router.post("/candidates/{cid}/bgv/file", status_code=201)
async def hr_bgv_file(cid: int, request: Request, file: UploadFile = File(...), db: Session = Depends(get_db),
                      current_user: Employee = Depends(require_admin)):
    """48 B2: the document behind an override (a PDF or a photo), encrypted on disk."""
    c = _cand(db, cid)
    data = await file.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(413, "The file can be up to 10 MB")
    ext = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png"}.get(svc._sniff(data) or "")
    if not ext:
        raise HTTPException(415, "A PDF, JPG or PNG file")
    os.makedirs(cand_svc.OFFERS_DIR, exist_ok=True)
    pb = svc.get(db, c)
    pb.bgv_file = f"bgv-{c.id}-{secrets.token_hex(6)}{ext}"
    filestore.write(os.path.join(cand_svc.OFFERS_DIR, pb.bgv_file), data)
    db.commit()
    log_action(db, "bgv_document_added", current_user.id, {"candidate": c.name}, request=request,
               resource_type="candidate", resource_id=c.id)
    return hr_view(cid, db, current_user)


@router.get("/candidates/{cid}/bgv/file")
def hr_bgv_file_get(cid: int, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_admin)):
    c = _cand(db, cid)
    pb = svc.get(db, c, create=False)
    path = os.path.join(cand_svc.OFFERS_DIR, os.path.basename(pb.bgv_file)) if pb and pb.bgv_file else None
    if not path or not os.path.exists(path):
        raise HTTPException(404, "File not found")
    log_action(db, "candidate_file_viewed", current_user.id, {"candidate_id": cid, "kind": "bgv"}, request=request,
               resource_type="candidate", resource_id=cid)
    ext = os.path.splitext(path)[1]
    return filestore.send(path, media_type={".pdf": "application/pdf", ".png": "image/png"}.get(ext, "image/jpeg"),
                          filename=f"background-check{ext}")


class AppointmentIn(BaseModel):
    signatory_id: Optional[int] = None


@router.post("/candidates/{cid}/appointment", status_code=201)
def hr_appointment(cid: int, request: Request, payload: Optional[AppointmentIn] = None, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    """48 A5: the letter for the chosen signatory to sign; .../appointment/send gives it to the candidate."""
    c = _cand(db, cid)
    o = svc.prepare_appointment(db, c, current_user, payload.signatory_id if payload else None)
    log_action(db, "appointment_made", current_user.id, {"candidate": c.name, "signatory": o.terms["signatory"]["name"]},
               request=request, resource_type="offer", resource_id=o.id)
    return cand_svc.offer_view(o)


@router.post("/candidates/{cid}/appointment/send")
def hr_appointment_send(cid: int, request: Request, db: Session = Depends(get_db),
                        current_user: Employee = Depends(require_admin)):
    c = _cand(db, cid)
    o = svc.send_appointment(db, c, current_user, _base(request))
    log_action(db, "appointment_sent", current_user.id, {"candidate": c.name}, request=request,
               resource_type="offer", resource_id=o.id)
    return cand_svc.offer_view(o)


class CountersignIn(BaseModel):
    drawing: Optional[str] = Field(None, max_length=420_000)          # 28 O: optional for HR


@router.post("/candidates/{cid}/appointment/countersign")
def hr_countersign(cid: int, request: Request, payload: Optional[CountersignIn] = None, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    c = _cand(db, cid)
    drawing = cand_svc.drawing_bytes(payload.drawing) if payload and payload.drawing else None
    o = svc.countersign(db, c, current_user, drawing)
    log_action(db, "appointment_countersigned", current_user.id, {"candidate": c.name}, request=request,
               resource_type="offer", resource_id=o.id)
    return hr_view(cid, db, current_user)
