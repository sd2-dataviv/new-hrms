"""
Roadmap 28 R: e-sign for any document.

  create / update / upload_pdf / set_estamp     a draft request (a template's text or an uploaded PDF)
  preview_pdf / page_png                        the document as the signers will see it (page images)
  send / send_many                              signers told in order (or all at once)
  link / send_otp / verify_otp / check_session  an outside signer's link, code and short session
  sign / decline                                a drawn signature, the typed name and a tick; or a reason
  final_pdf                                     the document, the signatures and the record page, sealed
  remind / cancel / replace_signer / daily      HR's actions and the daily reminders and expiry
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html as html_lib
import io
import os
import re
import secrets
import time
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.langs import LANGS
from app.models.employee import Employee
from app.models.esign import KIND_LABELS, KINDS, OPEN, SignEvent, SignLink, SignRequest, SignSigner, SignTemplate
from app.services.esign_templates import AUTO_FIELDS, STARTERS

DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "esign")
MAX_PDF = 20 * 1024 * 1024
MAX_PAGES = 50
MAX_MANY = 500
OTP_TTL = timedelta(minutes=10)
OTP_GAP = 60
OTP_PER_HOUR = 5
MAX_FAILS = 5
LOCK = timedelta(minutes=15)
SESSION_TTL = 3600
LINK_AFTER = timedelta(days=30)           # a link still opens the final copy this long after the end
REMIND_EVERY = timedelta(days=3)
PLACEHOLDER = re.compile(r"\{\{\s*([a-z0-9_]+)(?::(\d+))?\s*\}\}")


def sha(data: str | bytes) -> str:
    return hashlib.sha256(data.encode("utf-8") if isinstance(data, str) else data).hexdigest()


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


# ─────────────────────────────────────────────────────────────── files

def _path(name: str) -> str:
    return os.path.join(DIR, os.path.basename(name))


def _write(prefix: str, data: bytes, ext: str) -> str:
    from app.services import filestore
    os.makedirs(DIR, exist_ok=True)
    name = f"{prefix}-{secrets.token_hex(8)}.{ext}"
    filestore.write(_path(name), data)
    return name


def _read(name: str) -> bytes:
    from app.services import filestore
    return filestore.read(_path(name))


def _check_pdf(data: bytes, what: str = "file") -> int:
    if not data or len(data) > MAX_PDF:
        raise _err(what, "A PDF up to 20 MB")
    if data[:5] != b"%PDF-":
        raise _err(what, "This is not a PDF")
    from pypdf import PdfReader
    try:
        r = PdfReader(io.BytesIO(data))
        if r.is_encrypted:
            raise _err(what, "The PDF is password-protected: upload one without a password")
        n = len(r.pages)
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001
        raise _err(what, "The PDF could not be read")
    if n < 1 or n > MAX_PAGES:
        raise _err(what, f"A PDF of 1 to {MAX_PAGES} pages")
    return n


def _merge(parts: list[bytes]) -> bytes:
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter()
    for p in parts:
        for page in PdfReader(io.BytesIO(p)).pages:
            w.add_page(page)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def _page_count(pdf: bytes) -> int:
    from pypdf import PdfReader
    return len(PdfReader(io.BytesIO(pdf)).pages)


def _overlay(pdf: bytes, stamps: list[dict]) -> bytes:
    """Draw on pages: {page, x, y, w, h (fractions from the top left), png | None, caption, dashed}."""
    if not stamps:
        return pdf
    from pypdf import PdfReader, PdfWriter
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    r, w = PdfReader(io.BytesIO(pdf)), PdfWriter()
    for i, src in enumerate(r.pages):
        page = w.add_page(src)                            # pypdf 7: merge only on a page the writer holds
        mine = [s for s in stamps if s["page"] == i]
        if mine:
            mb = page.mediabox
            W, H, X0, Y0 = float(mb.width), float(mb.height), float(mb.left), float(mb.bottom)
            buf = io.BytesIO()
            c = canvas.Canvas(buf, pagesize=(W + X0, H + Y0))
            for s in mine:
                bx, bw, bh = X0 + s["x"] * W, s["w"] * W, s["h"] * H
                by = Y0 + H - (s["y"] + s["h"]) * H
                fs = max(5.0, min(8.0, bh * 0.16))
                if s.get("dashed"):
                    c.setDash(3, 2)
                    c.setStrokeColorRGB(0.4, 0.45, 0.6)
                    c.rect(bx, by, bw, bh)
                    c.setFillColorRGB(0.4, 0.45, 0.6)
                    c.setFont("Helvetica", fs)
                    c.drawString(bx + 3, by + bh / 2 - fs / 2, s.get("caption", "")[:60])
                    c.setDash()
                else:
                    if s.get("png"):
                        c.drawImage(ImageReader(io.BytesIO(s["png"])), bx, by + fs + 2, bw, max(bh - fs - 2, 4),
                                    preserveAspectRatio=True, mask="auto", anchor="sw")
                    c.setFillColorRGB(0.1, 0.1, 0.1)
                    c.setFont("Helvetica", fs)
                    c.drawString(bx, by + 1, s.get("caption", "")[:90])
            c.save()
            page.merge_page(PdfReader(io.BytesIO(buf.getvalue())).pages[0])
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


# ─────────────────────────────────────────────────────────────── the company and the people

def entity_of(db: Session, r: SignRequest):
    from app.models.org import LegalEntity
    from app.services import org_scope
    return (db.get(LegalEntity, r.entity_id) if r.entity_id else None) or org_scope.default_entity(db)


def _company(db: Session, ent) -> dict:
    name = (ent.legal_name or ent.name) if ent else settings.COMPANY_NAME
    addr = ((ent.address or "") if ent else "") or settings.COMPANY_ADDRESS
    return {"company": name, "company_address": " ".join(str(addr).split())}


def _addr(a) -> str:
    if isinstance(a, dict):
        return ", ".join(str(a[k]) for k in ("line", "city", "state", "pin", "country") if a.get(k))
    return str(a or "")


def party_of(db: Session, d: dict) -> dict:
    """The signer's name, phone, email and language, from the person they are (or as typed for someone outside)."""
    from app.models.candidate import Candidate
    from app.models.payee import Payee
    party = d.get("party") or "outside"
    out = {"party": party, "employee_id": None, "candidate_id": None, "payee_id": None,
           "name": (d.get("name") or "").strip(), "phone": (d.get("phone") or "").strip() or None,
           "email": (d.get("email") or "").strip().lower() or None, "language": d.get("language") or "en"}
    if party == "employee":
        e = db.get(Employee, d.get("employee_id") or 0)
        if e is None or not e.is_active:
            raise _err("signers", "Choose an active employee")
        out.update(employee_id=e.id, name=e.name, phone=e.phone, email=e.email, language=e.language or "en")
    elif party == "candidate":
        c = db.get(Candidate, d.get("candidate_id") or 0)
        if c is None:
            raise _err("signers", "Choose a joiner")
        out.update(candidate_id=c.id, name=c.name, phone=c.phone, email=c.email, language=c.language or "en")
    elif party == "payee":
        p = db.get(Payee, d.get("payee_id") or 0)
        if p is None or not p.is_active:
            raise _err("signers", "Choose an active payee")
        out.update(payee_id=p.id, name=p.name, phone=p.phone or out["phone"], email=p.email or out["email"])
    elif party != "outside":
        raise _err("signers", "Unknown kind of signer")
    if len(out["name"]) < 2:
        raise _err("signers", "Each signer needs a name")
    if out["language"] not in LANGS:
        out["language"] = "en"
    if party != "employee" and d.get("role") != "copy" and not (out["phone"] or out["email"]):
        raise _err("signers", f"{out['name']}: a phone or an email is needed to send the link and the code")
    if out["email"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", out["email"]):
        raise _err("signers", f"{out['name']}: the email doesn't look right")
    if party == "outside" and out["phone"]:
        from app.schemas.employee import _validate_phone
        try:
            out["phone"] = _validate_phone(out["phone"])
        except ValueError:
            raise _err("signers", f"{out['name']}: the phone number doesn't look right (digits only, 7 to 15)")
    return out


COMPANY_KEYS = ("company", "company_address")
PERSON_KEYS = ("name", "email", "phone", "designation", "department", "address", "employee_code", "joining_date")


def _freeze(db: Session, r: SignRequest, person: SignSigner | None = None, only: tuple | None = None) -> None:
    """The values filled in when the request is sent are kept on it: the signed copy shows what was signed,
    not later changes to the employee or company record. `only`: refresh just these keys (a replaced signer)."""
    if r.source != "template":
        return
    keys = set(fields_in(r.html or "")) | set(COMPANY_KEYS)
    auto = {k: v for k, v in auto_values(db, r, person).items() if k in keys and (only is None or k in only)}
    typed = {k: v for k, v in (r.fields or {}).items() if str(v).strip() and (only is None or k not in only)}
    r.fields = {**auto, **typed} if only is None else {**typed, **auto}


def _counterparty(r: SignRequest) -> SignSigner | None:
    return next((s for s in r.signers if s.role == "signer" and s.status != "replaced"), None)


def auto_values(db: Session, r: SignRequest, person: SignSigner | None = None) -> dict:
    from app.models.candidate import Candidate
    vals = {**_company(db, entity_of(db, r)), "today": datetime.utcnow().strftime("%d %B %Y"),
            "number": r.number if r.id else ""}
    s = person or _counterparty(r)
    if s is not None:
        vals.update(name=s.name, email=s.email or "", phone=s.phone or "")
        if s.employee_id:
            e = db.get(Employee, s.employee_id)
            if e:
                vals.update(designation=e.designation or "", department=e.department or "", address=_addr(e.address),
                            employee_code=e.employee_code or "",
                            joining_date=e.join_date.strftime("%d %B %Y") if e.join_date else "")
        elif s.candidate_id:
            c = db.get(Candidate, s.candidate_id)
            if c:
                vals.update(designation=c.designation or "", department=c.department or "",
                            joining_date=c.joining_date.strftime("%d %B %Y") if c.joining_date else "")
    return {k: v for k, v in vals.items() if v not in (None, "")}


# ─────────────────────────────────────────────────────────────── templates and fields

def fields_in(html: str) -> list[str]:
    seen = []
    for m in PLACEHOLDER.finditer(html or ""):
        if m.group(1) != "signature" and m.group(1) not in seen:
            seen.append(m.group(1))
    return seen


def spots_in(html: str) -> list[int]:
    return sorted({int(m.group(2)) for m in PLACEHOLDER.finditer(html or "") if m.group(1) == "signature" and m.group(2)})


def field_label(key: str) -> str:
    return AUTO_FIELDS.get(key) or key.replace("_", " ").capitalize()


def _sig_html(s: SignSigner, png: bytes | None) -> str:
    e = html_lib.escape
    if png:
        when = s.signed_at.strftime("%d %b %Y %H:%M") if s.signed_at else ""
        return (f"<img src='data:image/png;base64,{base64.b64encode(png).decode()}' style='height:48px'/><br/>"
                f"<span style='font-size:8px;color:#333'>Signed electronically by {e(s.name)}, {when} UTC</span>")
    return ("<div style='border:1px dashed #8a93ad;height:42px;width:190px;padding:3px;color:#6b7280;"
            f"font-size:9px'>Signature: {e(s.name)}</div>")


def fill(db: Session, r: SignRequest, *, signed: dict[int, bytes] | None = None, strict: bool = False,
         person: SignSigner | None = None) -> str:
    """The template's text with the fields filled (HTML-escaped) and each {{signature:N}} spot drawn."""
    vals = {**auto_values(db, r, person), **{k: str(v) for k, v in (r.fields or {}).items() if str(v).strip()}}
    asked = {f["key"]: f for f in r.signer_fields or []}            # Phase 5: filled by the signer
    who = answerer(r)
    if who is not None and who.answers:
        vals.update({k: answer_text(asked[k], v) for k, v in who.answers.items() if k in asked})
    by_pos = {s.position: s for s in r.signers if s.role in ("signer", "company") and s.status != "replaced"}
    missing = []

    def sub(m):
        key, pos = m.group(1), m.group(2)
        if key == "signature":
            s = by_pos.get(int(pos or 0))
            if s is None:
                if strict:
                    missing.append(f"signer {pos}")
                return "<div style='height:42px'></div>"
            return _sig_html(s, (signed or {}).get(s.position))
        v = vals.get(key)
        if v is None:
            if strict and key not in asked:
                missing.append(field_label(key))
            label = asked[key]["label"] if key in asked else field_label(key)
            return f"<span style='background:#fde68a'>[{html_lib.escape(label)}]</span>"
        return html_lib.escape(v).replace("\n", "<br/>")

    out = PLACEHOLDER.sub(sub, r.html or "")
    if strict and missing:
        raise HTTPException(422, "Fill in before sending: " + ", ".join(dict.fromkeys(missing)))
    return out


def wrap(db: Session, r: SignRequest, body: str) -> str:
    c = _company(db, entity_of(db, r))
    if r.sent_at is not None:                    # sent: the company as it was then
        c.update({k: (r.fields or {})[k] for k in COMPANY_KEYS if (r.fields or {}).get(k)})
    e = html_lib.escape
    return ("<html><head><meta charset='utf-8'/><style>@page{size:A4;margin:2cm 2cm 2.2cm 2cm;"
            "@frame footer{-pdf-frame-content:foot;bottom:0.8cm;margin-left:2cm;margin-right:2cm;height:1cm}}"
            "body{font-family:Helvetica,Arial,sans-serif;font-size:11px;line-height:1.45;color:#111}"
            "h2{font-size:15px;margin:6px 0 12px}p{margin:0 0 8px}</style></head><body>"
            f"<div style='border-bottom:2px solid #3f51b5;padding-bottom:6px;margin-bottom:14px'>"
            f"<b style='font-size:14px;color:#3f51b5'>{e(c['company'])}</b><br/>"
            f"<span style='font-size:9px;color:#555'>{e(c['company_address'])}</span></div>"
            f"{body}"
            f"<div id='foot' style='font-size:8px;color:#777;text-align:center'>{e(r.number if r.id else '')} · "
            f"{e(r.title)} · page <pdf:pagenumber/> of <pdf:pagecount/></div></body></html>")


def starters() -> list[dict]:
    return [{"key": k, "name": v["name"], "kind": v["kind"], "fields": fields_in(v["html"]),
             "spots": spots_in(v["html"])} for k, v in STARTERS.items()]


def typed_fields(html: str) -> list[str]:
    """Fields the app doesn't fill from the record: typed in for each request."""
    return [k for k in fields_in(html) if k not in AUTO_FIELDS]


SIGNER_KINDS = ("text", "long", "yes_no", "date")


def clean_signer_fields(items, html: str) -> list[dict]:
    """Phase 5: the template's placeholders the signer fills in (a disclosure form): label, kind, required."""
    have, out, seen = set(fields_in(html)), [], set()
    for n, i in enumerate(items or []):
        key = str((i or {}).get("key") or "").strip()
        if key not in have:
            raise _err("signer_fields", f"{{{{{key}}}}} is not in the text")
        if key in seen or key in AUTO_FIELDS:
            raise _err("signer_fields", f"{{{{{key}}}}} is filled by the app or listed twice")
        seen.add(key)
        label = str(i.get("label") or field_label(key)).strip()[:120]
        kind = i.get("kind") or "text"
        if kind not in SIGNER_KINDS:
            raise _err("signer_fields", "A field is text, long text, yes / no or a date")
        out.append({"key": key, "label": label, "kind": kind, "required": bool(i.get("required", True))})
    if len(out) > 30:
        raise _err("signer_fields", "At most 30 fields the signer fills")
    return out


def answerer(r: SignRequest) -> SignSigner | None:
    """Who fills the signer fields: the first person who signs (not the company)."""
    if not r.signer_fields:
        return None
    return next((s for s in signing(r) if s.role == "signer"), None)


def answer_text(field: dict, value) -> str:
    if field["kind"] == "yes_no":
        return "Yes" if value == "yes" else "No"
    if field["kind"] == "date" and value:
        return date.fromisoformat(str(value)).strftime("%d %b %Y")
    return str(value)


def check_answers(fields: list[dict], answers: dict | None) -> dict:
    out, answers = {}, answers or {}
    for f in fields:
        v = answers.get(f["key"])
        v = v.strip() if isinstance(v, str) else v
        if v in (None, ""):
            if f["required"]:
                raise HTTPException(422, [{"loc": ["body", "answers", f["key"]], "msg": "Required", "type": "missing"}])
            continue
        if f["kind"] == "yes_no" and v not in ("yes", "no"):
            raise HTTPException(422, [{"loc": ["body", "answers", f["key"]], "msg": "Yes or no", "type": "value_error"}])
        if f["kind"] == "date":
            try:
                date.fromisoformat(str(v))
            except ValueError:
                raise HTTPException(422, [{"loc": ["body", "answers", f["key"]], "msg": "A date, YYYY-MM-DD",
                                           "type": "value_error"}]) from None
        limit = 3000 if f["kind"] == "long" else 500
        out[f["key"]] = str(v)[:limit]
    return out


def template_view(t: SignTemplate) -> dict:
    asked = {f["key"] for f in t.signer_fields or []}
    typed = [k for k in typed_fields(t.html) if k not in asked]
    # QA round 2 AG-02: a misspelt field would silently become a typed one
    warn = ([f"Not filled automatically, typed in for each request: {', '.join('{{' + k + '}}' for k in typed)}. "
             "Check the spelling if one should come from the person's record."] if typed else [])
    return {"id": t.id, "name": t.name, "kind": t.kind, "entity_id": t.entity_id, "html": t.html,
            "version": t.version, "starter": t.starter, "is_active": t.is_active, "fields": fields_in(t.html),
            "typed_fields": typed, "warnings": warn, "signer_fields": t.signer_fields or [],
            "spots": spots_in(t.html), "updated_at": t.updated_at.isoformat() if t.updated_at else None}


def _clean_html(html: str) -> str:
    html = (html or "").strip()
    if not html or len(html) > 200_000:
        raise _err("html", "The text is empty or too long")
    if re.search(r"<\s*(script|iframe|object|embed|link|meta)\b|\bon\w+\s*=|javascript:", html, re.I):
        raise _err("html", "Scripts, frames and event handlers are not allowed in a template")
    return html


def save_template(db: Session, user: Employee, d: dict, t: SignTemplate | None = None) -> SignTemplate:
    html = _clean_html(d.get("html") if d.get("html") is not None else (t.html if t else ""))
    kind = d.get("kind") or (t.kind if t else "other")
    if kind not in KINDS:
        raise _err("kind", "Unknown kind")
    name = (d.get("name") or (t.name if t else "")).strip()
    if len(name) < 2:
        raise _err("name", "Give the template a name")
    if t is None:
        t = SignTemplate(name=name, kind=kind, html=html, entity_id=d.get("entity_id"), starter=d.get("starter"),
                         created_by=user.id, version=1,
                         signer_fields=clean_signer_fields(d.get("signer_fields"), html) or None)
        db.add(t)
    else:
        asked = clean_signer_fields(d["signer_fields"] if "signer_fields" in d else t.signer_fields, html) or None
        if html != t.html or asked != t.signer_fields:           # Phase 5: the signer's fields are part of it too
            t.version += 1
        t.name, t.kind, t.html, t.signer_fields = name, kind, html, asked
        if "entity_id" in d:
            t.entity_id = d.get("entity_id")
        if d.get("is_active") is not None:
            t.is_active = bool(d["is_active"])
    db.commit()
    db.refresh(t)
    return t


# ─────────────────────────────────────────────────────────────── drafts

def _event(db: Session, r: SignRequest, kind: str, signer: SignSigner | None = None, by: int | None = None,
           ip: str | None = None, agent: str | None = None, detail: str | None = None) -> None:
    db.add(SignEvent(request_id=r.id, signer_id=signer.id if signer else None, kind=kind, by=by, ip=ip,
                     agent=(agent or "")[:300] or None, detail=(detail or "")[:500] or None))


def _draft(r: SignRequest) -> None:
    if r.status != "draft":
        raise HTTPException(409, f"This request is {r.status.replace('_', ' ')}: only a draft can be changed")


def _apply(db: Session, r: SignRequest, d: dict) -> None:
    if d.get("title") is not None:
        t = d["title"].strip()
        if len(t) < 2:
            raise _err("title", "Give the request a title")
        r.title = t[:200]
    if d.get("kind") is not None:
        if d["kind"] not in KINDS:
            raise _err("kind", "Unknown kind")
        r.kind = d["kind"]
    if "entity_id" in d and d["entity_id"] is not None:
        from app.models.org import LegalEntity
        if db.get(LegalEntity, d["entity_id"]) is None:          # unknown, or outside a scoped HR's companies
            raise _err("entity_id", "Choose one of your companies")
        r.entity_id = d["entity_id"]
    if d.get("fields") is not None:
        r.fields = {str(k)[:40]: str(v)[:2000] for k, v in d["fields"].items()}
    if d.get("order") is not None:
        if d["order"] not in ("sequential", "parallel"):
            raise _err("order", "One after another, or all at once")
        r.order = d["order"]
    if d.get("expires_in_days") is not None:
        r.expires_days = max(1, min(int(d["expires_in_days"]), 90))
    if "message" in d:
        r.message = (d.get("message") or "").strip()[:500] or None
    if d.get("signer_download") is not None:
        r.signer_download = bool(d["signer_download"])
    if d.get("signers") is not None:
        _set_signers(db, r, d["signers"])
    if d.get("html") is not None and r.source == "template":
        r.html = _clean_html(d["html"])


def _set_signers(db: Session, r: SignRequest, rows: list[dict]) -> None:
    if len(rows) > 20:
        raise _err("signers", "Up to 20 people on one request")
    seen, made = set(), []
    for i, d in enumerate(rows, start=1):
        role = d.get("role") or "signer"
        if role not in ("signer", "company", "copy"):
            raise _err("signers", "Unknown role")
        if role == "company" and (d.get("party") or "employee") != "employee":
            raise _err("signers", "The company signs through an employee (e.g. a director or HR)")
        p = party_of(db, {**d, "party": "employee" if role == "company" else d.get("party")})
        key = (p["party"], p["employee_id"] or p["candidate_id"] or p["payee_id"] or p["email"] or p["phone"],
               "copy" if role == "copy" else "signs")          # one person never signs twice (e.g. as themselves and the company)
        if key in seen:
            raise _err("signers", f"{p['name']} is on the list twice")
        seen.add(key)
        boxes = []
        for b in d.get("boxes") or []:
            try:
                bx = {k: float(b[k]) for k in ("x", "y", "w", "h")}
                bx["page"] = int(b["page"])
            except (KeyError, TypeError, ValueError):
                raise _err("signers", "A signature box is not right")
            if not (0 <= bx["x"] < 1 and 0 <= bx["y"] < 1 and 0.02 <= bx["w"] <= 1 and 0.01 <= bx["h"] <= 1
                    and bx["x"] + bx["w"] <= 1.001 and bx["y"] + bx["h"] <= 1.001 and bx["page"] >= 0):
                raise _err("signers", "A signature box is outside the page")
            boxes.append(bx)
        made.append(SignSigner(position=i, role=role, boxes=boxes if role != "copy" else [],
                               **{k: p[k] for k in ("party", "employee_id", "candidate_id", "payee_id", "name",
                                                    "phone", "email", "language")}))
    for s in list(r.signers):                              # checked first, then replaced
        r.signers.remove(s)
    db.flush()
    r.signers.extend(made)
    db.flush()


def create(db: Session, user: Employee, d: dict) -> SignRequest:
    starter, template_id = d.get("starter"), d.get("template_id")
    r = SignRequest(title=(d.get("title") or "").strip() or "Document to sign", kind=d.get("kind") or "other",
                    source="template", created_by=user.id, fields={}, status="draft")
    if template_id:
        t = db.get(SignTemplate, template_id)
        if t is None or not t.is_active:
            raise _err("template_id", "Choose an active template")
        r.template_id, r.template_version, r.html, r.kind = t.id, t.version, t.html, d.get("kind") or t.kind
        r.entity_id, r.signer_fields = t.entity_id, t.signer_fields       # Phase 5: as the template has them now
        if not d.get("title"):
            r.title = t.name
    elif starter:
        st = STARTERS.get(starter)
        if st is None:
            raise _err("starter", "Unknown starter template")
        r.starter, r.html, r.kind = starter, st["html"], d.get("kind") or st["kind"]
        if not d.get("title"):
            r.title = st["name"]
    elif d.get("html"):
        r.html = _clean_html(d["html"])
    else:
        raise _err("template_id", "Choose a template, or upload a PDF")
    db.add(r)
    db.flush()
    _apply(db, r, {k: v for k, v in d.items() if k not in ("html",) or not (template_id or starter)})
    _event(db, r, "created", by=user.id)
    db.commit()
    db.refresh(r)
    return r


def upload_pdf(db: Session, user: Employee, filename: str, data: bytes, d: dict) -> SignRequest:
    n = _check_pdf(data)
    r = SignRequest(title=(d.get("title") or os.path.splitext(filename or "")[0] or "Document to sign")[:200],
                    kind=d.get("kind") or "other", source="pdf", created_by=user.id, fields={}, status="draft",
                    original_file=_write("orig", data, "pdf"), original_name=(filename or "document.pdf")[:200],
                    pages=n, entity_id=d.get("entity_id"))
    if r.kind not in KINDS:
        raise _err("kind", "Unknown kind")
    db.add(r)
    db.flush()
    _event(db, r, "created", by=user.id, detail=f"PDF {r.original_name}, {n} pages")
    db.commit()
    db.refresh(r)
    return r


def update(db: Session, user: Employee, r: SignRequest, d: dict) -> SignRequest:
    _draft(r)
    _apply(db, r, d)
    db.commit()
    db.refresh(r)
    return r


def _estamp_pages(r: SignRequest) -> int:
    return _page_count(_read(r.estamp_file)) if r.estamp_file else 0


def set_estamp(db: Session, r: SignRequest, data: bytes | None) -> SignRequest:
    _draft(r)
    before = _estamp_pages(r)
    if data is None:
        r.estamp_file = None
    else:
        _check_pdf(data)
        r.estamp_file = _write("estamp", data, "pdf")
    shift = _estamp_pages(r) - before
    if shift:                                              # boxes point at the pages as shown
        for s in r.signers:
            s.boxes = [{**b, "page": b["page"] + shift} for b in (s.boxes or []) if b["page"] + shift >= 0]
    db.commit()
    db.refresh(r)
    return r


# ─────────────────────────────────────────────────────────────── the document as shown

def _body_pdf(db: Session, r: SignRequest, *, strict: bool, signed: dict[int, bytes] | None = None) -> bytes:
    from app.services import document_service
    if r.source == "pdf":
        return _read(r.original_file)
    return document_service.html_to_pdf(wrap(db, r, fill(db, r, signed=signed, strict=strict)))


def _boxes_shown(r: SignRequest) -> list[dict]:
    return [{**b, "dashed": True, "caption": f"Sign here: {s.name}"}
            for s in r.signers if s.role in ("signer", "company") and s.status != "replaced" for b in (s.boxes or [])]


def preview_pdf(db: Session, r: SignRequest, *, strict: bool = False) -> bytes:
    parts = ([_read(r.estamp_file)] if r.estamp_file else []) + [_body_pdf(db, r, strict=strict)]
    pdf = _merge(parts) if len(parts) > 1 else parts[0]
    return _overlay(pdf, _boxes_shown(r)) if r.source == "pdf" else pdf


def doc_pdf(r: SignRequest) -> bytes:
    if not r.doc_file:
        raise HTTPException(404, "The document is not ready")
    return _read(r.doc_file)


def mask(phone: str | None) -> str:
    p = phone or ""
    return p[:3] + "x" * max(len(p) - 7, 0) + p[-4:] if len(p) > 7 else p


def mask_email(email: str | None) -> str:
    if not email or "@" not in email:
        return email or ""
    user, dom = email.split("@", 1)
    return (user[:2] + "x" * max(len(user) - 2, 1)) + "@" + dom


def view_mark(s: SignSigner) -> str:
    who = mask(s.phone) if s.phone else mask_email(s.email)
    return f"{s.name} | {who} | {datetime.utcnow():%d %b %Y %H:%M} UTC"


def page_png(pdf: bytes, i: int, mark: str) -> bytes:
    from app.services import letter_view
    return letter_view.pdf_page_png(pdf, i, mark)


# ─────────────────────────────────────────────────────────────── sending

def signing(r: SignRequest) -> list[SignSigner]:
    return [s for s in r.signers if s.role in ("signer", "company") and s.status != "replaced"]


def _check_ready(db: Session, r: SignRequest) -> None:
    signers = signing(r)
    if not signers:
        raise _err("signers", "Add at least one person to sign")
    if r.source == "template":
        if not (r.html or "").strip():
            raise _err("html", "The document is empty")
        for pos in spots_in(r.html):
            if pos not in {s.position for s in signers}:
                raise _err("signers", f"The document has a signature spot for signer {pos}: add that signer, "
                                      "or remove the spot")
    else:
        n = (r.pages or 0) + _estamp_pages(r)
        for s in signers:
            if any(b["page"] >= n for b in s.boxes or []):
                raise _err("signers", f"{s.name}: a signature box is on a page that doesn't exist")


def _expire_if_due(db: Session, r: SignRequest) -> None:
    if r.status in OPEN and r.expires_at and r.expires_at < datetime.utcnow():
        r.status = "expired"
        _event(db, r, "expired")
        db.commit()


def send(db: Session, user: Employee, r: SignRequest, base: str) -> SignRequest:
    _draft(r)
    _check_ready(db, r)
    _freeze(db, r)
    pdf = preview_pdf(db, r, strict=True)
    r.doc_file, r.doc_sha256 = _write("doc", pdf, "pdf"), sha(pdf)
    if r.source == "template":
        r.pages = _page_count(pdf) - _estamp_pages(r)
    now = datetime.utcnow()
    r.status, r.sent_at, r.expires_at = "sent", now, now + timedelta(days=r.expires_days or 14)
    _event(db, r, "sent", by=user.id)
    db.commit()
    _turn(db, r, base)
    db.refresh(r)
    return r


def _turn(db: Session, r: SignRequest, base: str) -> None:
    """Tell whoever may sign now: the next one in order, or everyone at once."""
    left = [s for s in signing(r) if s.status in ("pending", "waiting")]
    if r.order == "sequential":
        left = left[:1]
    for s in left:
        if s.status == "pending":
            s.status = "waiting"
            db.commit()
            _notify_signer(db, r, s, base)


def _company_name(db: Session, r: SignRequest) -> str:
    return _company(db, entity_of(db, r))["company"]


def new_link(db: Session, s: SignSigner, r: SignRequest) -> str:
    from app.services import secretbox
    for l in s.links:
        if l.revoked_at is None:
            l.revoked_at = datetime.utcnow()
    raw = secrets.token_urlsafe(32)
    db.add(SignLink(signer_id=s.id, token_sha256=sha(raw), token_sealed=secretbox.seal(raw), otp_sends=[],
                    expires_at=(r.expires_at or datetime.utcnow() + timedelta(days=14)) + LINK_AFTER))
    db.flush()
    return raw


def live_token(s: SignSigner) -> str | None:
    from app.services import secretbox
    for l in sorted(s.links, key=lambda x: x.id, reverse=True):
        if l.revoked_at is None and l.expires_at > datetime.utcnow() and l.token_sealed:
            try:
                return secretbox.open_(l.token_sealed)
            except Exception:  # noqa: BLE001
                return None
    return None


def _email(db: Session, s: SignSigner, event: str, subject: str, text: str, code: str | None = None):
    """Email through SMTP; logged like the phone messages (the "test" provider only logs it)."""
    from app.services import messaging
    log = messaging.notify_email(db, s.email, event, subject, text, lang=s.language, candidate_id=s.candidate_id,
                                 employee_id=s.employee_id, code=code)
    return log if log.status in ("test", "sent") else None


def _message(db: Session, r: SignRequest, s: SignSigner, event: str, **params):
    """A message to a signer outside the app: their phone first, else their email."""
    from app.services import messaging
    params = {"name": s.name.split(" ")[0], "company": _company_name(db, r), "doc": r.title, **params}
    if s.phone:
        ent = entity_of(db, r)
        log = messaging.notify_phone(db, s.phone, ent.country if ent else None, event, lang=s.language,
                                     candidate_id=s.candidate_id, **params)
        if log is not None:
            return log
    if s.email:
        lang = s.language if s.language in messaging.TEXTS else "en"
        body = messaging.render(event, lang, params)
        return _email(db, s, event, f"{params['company']}: {r.title}", body, code=params.get("code"))
    return None


def _notify_signer(db: Session, r: SignRequest, s: SignSigner, base: str, reminder: bool = False) -> None:
    from app.services import messaging
    from app.services.notification_service import notify
    event = "sign_reminder" if reminder else "sign_request"
    if s.party == "employee" and s.employee_id:
        emp = db.get(Employee, s.employee_id)
        link = f"{base}/my-documents?tab=sign"
        notify(db, s.employee_id, title="Reminder: a document to sign" if reminder else "A document to sign",
               message=f"{r.title} ({r.number})", category="approval", link="/my-documents?tab=sign",
               event=event, params={"doc": r.title, "number": r.number})
        messaging.notify_employee(db, emp, event, name=(emp.name or "").split(" ")[0], company=_company_name(db, r),
                                  doc=r.title, link=link)
    else:
        raw = live_token(s) if reminder else None
        raw = raw or new_link(db, s, r)
        db.commit()
        _message(db, r, s, event, link=f"{base}/sign/{raw}")
    now = datetime.utcnow()
    if reminder:
        s.reminded_at = now
    else:
        s.notified_at = now
    _event(db, r, "reminded" if reminder else "notified", s)
    db.commit()


def _people(db: Session, d: dict) -> list[Employee]:
    q = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
    if d.get("employee_ids"):
        ids = d["employee_ids"] if isinstance(d["employee_ids"], list) else [d["employee_ids"]]
        if any(isinstance(i, bool) or not str(i).strip().isdigit() for i in ids):
            raise _err("employee_ids", "Choose people from the list")
        q = q.filter(Employee.id.in_([int(str(i).strip()) for i in ids][:MAX_MANY]))
    else:
        if not (d.get("department") or d.get("location_id") or d.get("entity_id")):
            raise _err("employee_ids", "Choose the people, a department, a site or a company")
        if d.get("department"):
            q = q.filter(Employee.department == d["department"])
        if d.get("location_id"):
            q = q.filter(Employee.location_id == d["location_id"])
        if d.get("entity_id"):
            from app.models.location import Location
            q = q.filter(Employee.location_id.in_(db.query(Location.id).filter(Location.entity_id == d["entity_id"])))
    people = q.order_by(Employee.name).limit(MAX_MANY + 1).all()
    if not people:
        raise _err("employee_ids", "Nobody matches")
    if len(people) > MAX_MANY:
        raise _err("employee_ids", f"Up to {MAX_MANY} people at a time")
    return people


def send_many(db: Session, user: Employee, d: dict, base: str) -> dict:
    """One template to many employees: each gets their own request (their own fields, their own copy)."""
    if not (d.get("template_id") or d.get("starter")):
        raise _err("template_id", "Sending to many works with a template")
    people = _people(db, d)
    company_id = d.get("company_signer_id")
    batch = secrets.token_hex(5)
    made, failed = [], []
    for e in people:
        rows = [{"party": "employee", "employee_id": e.id, "role": "signer"}]
        if company_id:
            rows.append({"party": "employee", "employee_id": company_id, "role": "company"})
        try:
            r = create(db, user, {**{k: d.get(k) for k in ("template_id", "starter", "kind", "fields", "order",
                                                            "expires_in_days", "message", "signer_download",
                                                            "entity_id")},
                                  "title": f"{(d.get('title') or '').strip() or 'Document to sign'}: {e.name}",
                                  "signers": rows})
            r.batch = batch
            db.commit()
            send(db, user, r, base)
            made.append(r.id)
        except HTTPException as ex:
            db.rollback()
            failed.append({"employee_id": e.id, "name": e.name, "error": ex.detail if isinstance(ex.detail, str)
                           else "; ".join(x.get("msg", "") for x in ex.detail)})
    return {"batch": batch, "sent": len(made), "ids": made, "failed": failed}


# ─────────────────────────────────────────────────────────────── HR's actions

def _open(r: SignRequest) -> None:
    if r.status not in OPEN:
        raise HTTPException(409, f"This request is {r.status.replace('_', ' ')}")


def remind(db: Session, user: Employee, r: SignRequest, base: str) -> int:
    _expire_if_due(db, r)
    _open(r)
    n = 0
    for s in signing(r):
        if s.status == "waiting":
            _notify_signer(db, r, s, base, reminder=True)
            n += 1
    return n


def resend(db: Session, user: Employee, r: SignRequest, s: SignSigner, base: str) -> None:
    _expire_if_due(db, r)
    _open(r)
    if s.status != "waiting":
        raise HTTPException(409, f"{s.name} can't sign now ({s.status})")
    if s.party != "employee":
        new_link(db, s, r)                       # the old link stops working
        db.commit()
    _notify_signer(db, r, s, base, reminder=True)


def cancel(db: Session, user: Employee, r: SignRequest, reason: str) -> SignRequest:
    if r.status not in ("draft", *OPEN):
        raise HTTPException(409, f"This request is {r.status.replace('_', ' ')}")
    r.status, r.cancelled_at, r.cancel_reason = "cancelled", datetime.utcnow(), (reason or "").strip()[:300] or None
    for s in r.signers:
        for l in s.links:
            l.revoked_at = l.revoked_at or datetime.utcnow()
    _event(db, r, "cancelled", by=user.id, detail=r.cancel_reason)
    db.commit()
    return r


def replace_signer(db: Session, user: Employee, r: SignRequest, s: SignSigner, d: dict, base: str) -> SignSigner:
    _expire_if_due(db, r)
    if r.status not in ("draft", *OPEN):
        raise HTTPException(409, f"This request is {r.status.replace('_', ' ')}")
    if s.status in ("signed", "declined", "replaced"):
        raise HTTPException(409, f"{s.name} has already {s.status}")
    p = party_of(db, {**d, "role": s.role, "party": "employee" if s.role == "company" else d.get("party")})
    new = SignSigner(request_id=r.id, position=s.position, role=s.role, boxes=s.boxes or [], status="pending",
                     **{k: p[k] for k in ("party", "employee_id", "candidate_id", "payee_id", "name", "phone", "email",
                                          "language")})
    s.status = "replaced"
    for l in s.links:
        l.revoked_at = l.revoked_at or datetime.utcnow()
    db.add(new)
    db.flush()
    _event(db, r, "replaced", new, by=user.id, detail=f"{s.name} -> {new.name}")
    db.commit()
    db.refresh(r)
    if (r.status in OPEN and r.source == "template" and s.role == "signer" and _counterparty(r) is new
            and not any(x.status == "signed" for x in signing(r))):
        _freeze(db, r, new, PERSON_KEYS)              # nobody signed yet: the document names the new person
        pdf = preview_pdf(db, r)
        r.doc_file, r.doc_sha256 = _write("doc", pdf, "pdf"), sha(pdf)
        db.commit()
    if r.status in OPEN:
        _turn(db, r, base)
    return new


# ─────────────────────────────────────────────────────────────── links and codes (outside signers)

def link(db: Session, raw: str) -> SignLink:
    if not raw or len(raw) > 100:
        raise HTTPException(404, "This link is not valid. Check that you opened the whole link from the message.")
    l = db.query(SignLink).filter(SignLink.token_sha256 == sha(raw)).first()
    if l is None:
        raise HTTPException(404, "This link is not valid. Check that you opened the whole link from the message.")
    r = l.signer.request
    _expire_if_due(db, r)
    if l.revoked_at is not None:
        if r.status == "cancelled":
            raise HTTPException(410, "This request was cancelled. Please contact the sender if you have questions.")
        raise HTTPException(410, "This link was replaced by a newer one. Please open the latest message.")
    if l.expires_at < datetime.utcnow():
        raise HTTPException(410, "This link has expired. Please ask the sender for a new one.")
    if l.opened_at is None:
        l.opened_at = datetime.utcnow()
        _event(db, r, "opened", l.signer)
        db.commit()
    return l


def send_otp(db: Session, l: SignLink) -> dict:
    now = datetime.utcnow()
    s, r = l.signer, l.signer.request
    if l.locked_until and l.locked_until > now:
        raise HTTPException(429, f"Too many wrong codes. Try again after {l.locked_until:%H:%M} UTC.",
                            headers={"Retry-After": str(int((l.locked_until - now).total_seconds()))})
    pending = bool(l.otp_sha256) and bool(l.otp_expires_at) and l.otp_expires_at > now
    if pending and l.otp_sent_at and (now - l.otp_sent_at).total_seconds() < OTP_GAP:
        wait = OTP_GAP - int((now - l.otp_sent_at).total_seconds())
        from app.core.errors import AppError
        raise AppError(429, f"A code was just sent. You can ask for a new one in {wait} seconds.",
                       code="otp_recently_sent", headers={"Retry-After": str(wait)})
    recent = [t for t in (l.otp_sends or []) if now.timestamp() - t < 3600]
    if len(recent) >= OTP_PER_HOUR:
        raise HTTPException(429, "Too many codes asked for in an hour. Please try again later.",
                            headers={"Retry-After": "900"})
    code = f"{secrets.randbelow(1_000_000):06d}"
    l.otp_sha256 = sha(f"sign:{l.id}:{code}")
    l.otp_expires_at, l.otp_sent_at = now + OTP_TTL, now
    l.otp_sends = [*recent, now.timestamp()]
    db.commit()
    log = _message(db, r, s, "sign_code", code=code)
    if log is None:
        raise HTTPException(503, "We could not send the code just now. Please try again in a minute.")
    l.otp_channel = "email" if log.channel == "email" else "phone"
    _event(db, r, "code_sent", s, detail=l.otp_channel)
    db.commit()
    shown = mask_email(log.to) if log.channel == "email" else mask(log.to)
    return {"sent_to": shown, "channel": l.otp_channel, "resend_in": OTP_GAP}


def verify_otp(db: Session, l: SignLink, code: str, ip: str | None = None, agent: str | None = None) -> str:
    now = datetime.utcnow()
    if l.locked_until and l.locked_until > now:
        raise HTTPException(429, f"Too many wrong codes. Try again after {l.locked_until:%H:%M} UTC.",
                            headers={"Retry-After": str(int((l.locked_until - now).total_seconds()))})
    if not l.otp_sha256 or not l.otp_expires_at:
        raise HTTPException(409, "Ask for a code first.")
    if l.otp_expires_at < now:
        raise HTTPException(410, "This code has expired. Ask for a new one.")
    if not hmac.compare_digest(l.otp_sha256, sha(f"sign:{l.id}:{(code or '').strip()}")):
        l.otp_fails = (l.otp_fails or 0) + 1
        left = MAX_FAILS - l.otp_fails
        if left <= 0:
            l.locked_until, l.otp_fails, l.otp_sha256 = now + LOCK, 0, None
            db.commit()
            raise HTTPException(429, "Too many wrong codes. Please wait 15 minutes, then ask for a new code.",
                                headers={"Retry-After": str(int(LOCK.total_seconds()))})
        db.commit()
        raise HTTPException(422, [{"loc": ["body", "code"], "msg": f"That code is not right. {left} tries left.",
                                   "type": "value_error"}])
    l.otp_sha256, l.otp_fails, l.verified_at = None, 0, now
    _event(db, l.signer.request, "code_verified", l.signer, ip=ip, agent=agent, detail=l.otp_channel)
    db.commit()
    return session_for(l)


def session_for(l: SignLink) -> str:
    msg = f"{l.id}.{int(time.time()) + SESSION_TTL}"
    sig = hmac.new(settings.SECRET_KEY.encode(), f"sign-link:{msg}".encode(), hashlib.sha256).hexdigest()
    return f"{msg}.{sig}"


def check_session(l: SignLink, token: str | None) -> None:
    try:
        lid, exp, sig = (token or "").split(".")
        good = hmac.new(settings.SECRET_KEY.encode(), f"sign-link:{lid}.{exp}".encode(), hashlib.sha256).hexdigest()
        ok = int(lid) == l.id and int(exp) > time.time() and hmac.compare_digest(sig, good)
    except (ValueError, TypeError):
        ok = False
    if not ok:
        raise HTTPException(401, "Please enter the code we sent you first.")


# ─────────────────────────────────────────────────────────────── signing

def _norm(name: str) -> str:
    return " ".join("".join(ch for ch in (name or "").casefold() if ch.isalnum() or ch.isspace()).split())


def can_sign(r: SignRequest, s: SignSigner) -> bool:
    return r.status in OPEN and s.status == "waiting" and s.role in ("signer", "company") \
        and not (r.expires_at and r.expires_at < datetime.utcnow())


def _check_turn(db: Session, r: SignRequest, s: SignSigner) -> None:
    _expire_if_due(db, r)
    if r.status not in OPEN:
        raise HTTPException(409, {"expired": "This request has expired. Please ask the sender for a new one.",
                                  "cancelled": "This request was cancelled.",
                                  "completed": "Everyone has signed: thank you!",
                                  "declined": "This request was declined."}.get(r.status, f"This request is {r.status}"))
    if s.status == "signed":
        raise HTTPException(409, "You have already signed: thank you!")
    if s.status != "waiting":
        raise HTTPException(409, "It isn't your turn yet: you will get a message when it is.")


def sign(db: Session, r: SignRequest, s: SignSigner, full_name: str, drawing: bytes, *, ip: str | None,
         agent: str | None, verified_by: str, verified_at: datetime | None, base: str,
         answers: dict | None = None) -> SignRequest:
    # one signature at a time: a double click (or two signers at once) can't complete the request twice
    db.query(SignRequest).filter(SignRequest.id == r.id).with_for_update().populate_existing().one()
    for x in r.signers:
        db.refresh(x)
    _check_turn(db, r, s)
    if _norm(full_name) != _norm(s.name):
        raise _err("full_name", "Type your full name exactly as it is written on the request.")
    if answerer(r) is s:                                         # Phase 5: the form's questions come first
        s.answers = check_answers(r.signer_fields, answers)
    now = datetime.utcnow()
    s.drawing_file = _write(f"sig-{r.id}-{s.id}", drawing, "png")
    s.typed_name, s.signed_at, s.status = full_name.strip()[:120], now, "signed"
    s.ip, s.agent, s.verified_by, s.verified_at = ip, (agent or "")[:300] or None, verified_by, verified_at
    _event(db, r, "signed", s, ip=ip, agent=agent)
    left = [x for x in signing(r) if x.status != "signed"]
    r.status = "partly_signed" if left else r.status
    db.commit()
    if left:
        _turn(db, r, base)
    else:
        _complete(db, r, base)
    db.refresh(r)
    return r


def decline(db: Session, r: SignRequest, s: SignSigner, reason: str, *, ip: str | None, agent: str | None) -> SignRequest:
    from app.services.notification_service import notify
    _check_turn(db, r, s)
    if len((reason or "").strip()) < 3:
        raise _err("reason", "Say why you decline (at least 3 characters)")      # 39 BUG-10
    s.status, s.decline_reason = "declined", (reason or "").strip()[:500] or None
    r.status = "declined"
    for x in r.signers:
        for l in x.links:
            if x.id != s.id:
                l.revoked_at = l.revoked_at or datetime.utcnow()
    _event(db, r, "declined", s, ip=ip, agent=agent, detail=s.decline_reason)
    db.commit()
    if r.created_by:
        notify(db, r.created_by, title="A document was declined",
               message=f"{s.name} declined {r.title} ({r.number})" + (f": {s.decline_reason}" if s.decline_reason else ""),
               category="approval", link=f"/agreements/{r.id}")
    return r


# ─────────────────────────────────────────────────────────────── the final PDF

def _drawing(s: SignSigner) -> bytes | None:
    try:
        return _read(s.drawing_file) if s.drawing_file else None
    except HTTPException:
        return None


def _how(s: SignSigner) -> str:
    return {"code_phone": f"One-time code to the phone {mask(s.phone)}",
            "code_email": f"One-time code to the email {mask_email(s.email)}",
            "sign_in": "Signed in to the HR app"}.get(s.verified_by or "", s.verified_by or "-")


def record_html(db: Session, r: SignRequest) -> str:
    e = html_lib.escape
    rows = ""
    for s in signing(r):
        png = _drawing(s)
        img = (f"<img src='data:image/png;base64,{base64.b64encode(png).decode()}' style='height:50px'/>"
               if png else "")
        role = "For the company" if s.role == "company" else "Signer"
        rows += ("<table style='border-collapse:collapse;width:100%;margin-bottom:10px'>"
                 + "".join(f"<tr><td style='padding:3px 6px;border:1px solid #ccc;width:32%'><b>{e(k)}</b></td>"
                           f"<td style='padding:3px 6px;border:1px solid #ccc;font-family:monospace'>{e(str(v))}</td></tr>"
                           for k, v in [(f"{role} {s.position}", s.name), ("Typed name", s.typed_name or "-"),
                                        ("Identity", _how(s)),
                                        ("Signed at (UTC)", s.signed_at.isoformat(timespec='seconds') if s.signed_at else "-"),
                                        ("IP address", s.ip or "-"), ("Browser", (s.agent or "-")[:150])])
                 + f"<tr><td style='padding:3px 6px;border:1px solid #ccc'><b>Signature (drawn)</b></td>"
                   f"<td style='padding:3px 6px;border:1px solid #ccc'>{img}</td></tr></table>")
    who = answerer(r)
    if who is not None and who.answers:                          # Phase 5: what the signer filled in
        asked = {f["key"]: f for f in r.signer_fields or []}
        rows += ("<p><b>Filled in by " + e(who.name) + "</b></p><table style='border-collapse:collapse;width:100%'>"
                 + "".join(f"<tr><td style='padding:3px 6px;border:1px solid #ccc;width:32%'>{e(asked[k]['label'])}</td>"
                           f"<td style='padding:3px 6px;border:1px solid #ccc'>{e(answer_text(asked[k], v))}</td></tr>"
                           for k, v in who.answers.items() if k in asked) + "</table>")
    copies = ", ".join(s.name for s in r.signers if s.role == "copy")
    return ("<html><head><meta charset='utf-8'/><style>@page{size:A4;margin:1.8cm}"
            "body{font-family:Helvetica,Arial,sans-serif;font-size:10px;color:#111}</style></head><body>"
            f"<h3>Electronic signature record: {e(r.number)}</h3>"
            f"<p><b>{e(r.title)}</b> ({e(KIND_LABELS.get(r.kind, r.kind))}), sent by "
            f"{e(r.creator.name if r.creator else '-')} on {r.sent_at:%d %b %Y %H:%M} UTC, completed on "
            f"{(r.completed_at or datetime.utcnow()):%d %b %Y %H:%M} UTC.</p>"
            f"<p>Each signer opened the document, confirmed who they are as shown, drew their signature on the screen, "
            f"typed their full name and ticked that they agree. The file is sealed with the company's digital seal: "
            f"any change to it shows.</p>"
            f"<p><b>SHA-256 of the document as shown to the signers:</b><br/><span style='font-family:monospace'>"
            f"{e(r.doc_sha256 or '-')}</span></p>"
            + (f"<p><b>Copy to:</b> {e(copies)}</p>" if copies else "")
            + rows + "</body></html>")


def _final_bytes(db: Session, r: SignRequest) -> bytes:
    from app.services import document_service
    signers = signing(r)
    drawings = {s.position: _drawing(s) for s in signers}
    if r.source == "template":
        body = document_service.html_to_pdf(wrap(db, r, fill(db, r, signed=drawings)))
        doc = _merge([_read(r.estamp_file), body]) if r.estamp_file else body
    else:
        base = _read(r.original_file)
        doc = _merge([_read(r.estamp_file), base]) if r.estamp_file else base
        stamps = [{**b, "png": drawings.get(s.position),
                   "caption": f"{s.name}, {s.signed_at:%d %b %Y %H:%M} UTC" if s.signed_at else s.name}
                  for s in signers for b in (s.boxes or [])]
        doc = _overlay(doc, stamps)
    return _merge([doc, document_service.html_to_pdf(record_html(db, r))])


def _complete(db: Session, r: SignRequest, base: str) -> None:
    from app.services import pdf_seal
    r.completed_at = datetime.utcnow()
    pdf = _final_bytes(db, r)
    try:
        pdf = pdf_seal.seal_pdf(db, entity_of(db, r), pdf, f"{r.number}: signed electronically")
        r.sealed = True
    except Exception as ex:  # noqa: BLE001  (a signature is never lost over the seal)
        import logging
        logging.getLogger(__name__).warning("PDF seal failed: %s", ex)
        r.sealed = False
    r.final_file, r.final_sha256, r.status = _write(f"final-{r.id}", pdf, "pdf"), sha(pdf), "completed"
    _event(db, r, "completed")
    db.commit()
    _deliver(db, r, pdf, base)
    from app.services import signer_forms
    signer_forms.on_complete(db, r)                              # Phase 5: a joiner's form is done
    from app.services import exit_details
    try:
        exit_details.on_signed(db, r)                            # §80: a separation checklist is filed on the exit
    except Exception:  # noqa: BLE001  (the signature stands; HR has the copy under Agreements)
        db.rollback()
        import logging
        logging.getLogger(__name__).exception("separation checklist %s", r.id)


def _deliver(db: Session, r: SignRequest, pdf: bytes, base: str) -> None:
    """The final copy: into employees' documents; a link for the others (unless HR turned it off)."""
    from app.services.notification_service import notify
    done = set()
    for s in r.signers:
        if s.status == "replaced":
            continue
        if s.employee_id:
            if s.employee_id in done:
                continue
            done.add(s.employee_id)
            if r.signer_download:
                _to_vault(db, r, s.employee_id, pdf)
            notify(db, s.employee_id, title="Signed by everyone", message=f"{r.title} ({r.number})",
                   category="general", link="/my-documents?tab=sign", event="sign_done",
                   params={"doc": r.title, "number": r.number})
        elif r.signer_download:
            raw = live_token(s) or new_link(db, s, r)
            db.commit()
            _message(db, r, s, "sign_done", link=f"{base}/sign/{raw}")
    if r.created_by and r.created_by not in done:
        notify(db, r.created_by, title="Signed by everyone", message=f"{r.title} ({r.number})", category="approval",
               link=f"/agreements/{r.id}")
    db.commit()


def _to_vault(db: Session, r: SignRequest, employee_id: int, pdf: bytes) -> None:
    from app.models.document import Document
    from app.routers.documents import DOCS_DIR
    from app.services import filestore, signature_service
    name = f"signed_agreement_{employee_id}_{r.id}_{secrets.token_hex(4)}.pdf"
    path = os.path.join(DOCS_DIR, name)
    filestore.write(path, pdf, scan=False)
    db.add(Document(employee_id=employee_id, document_type="signed_agreement", filename=name, file_path=path,
                    created_by=r.created_by, status="published", published_at=datetime.utcnow(),
                    published_by=r.created_by, is_confidential=True, content_hash=signature_service.content_hash(pdf)))


def final_pdf(r: SignRequest) -> bytes:
    if r.status != "completed" or not r.final_file:
        raise HTTPException(404, "Not signed by everyone yet")
    return _read(r.final_file)


# ─────────────────────────────────────────────────────────────── the daily job

def daily(db: Session, base: str, now: datetime | None = None) -> dict:
    now = now or datetime.utcnow()
    expired = reminded = 0
    for r in db.query(SignRequest).filter(SignRequest.status.in_(OPEN)).all():
        if r.expires_at and r.expires_at < now:
            r.status = "expired"
            _event(db, r, "expired")
            db.commit()
            expired += 1
            continue
        for s in signing(r):
            last = s.reminded_at or s.notified_at
            if s.status == "waiting" and last and now - last >= REMIND_EVERY:
                _notify_signer(db, r, s, base, reminder=True)
                reminded += 1
    return {"expired": expired, "reminded": reminded}


# ─────────────────────────────────────────────────────────────── views

def signer_view(s: SignSigner, full: bool = False) -> dict:
    out = {"id": s.id, "position": s.position, "role": s.role, "party": s.party, "name": s.name,
           "status": s.status, "employee_id": s.employee_id, "candidate_id": s.candidate_id, "payee_id": s.payee_id,
           "signed_at": s.signed_at.isoformat() if s.signed_at else None, "decline_reason": s.decline_reason,
           "boxes": s.boxes or []}
    if s.role == "copy" and s.status == "pending":                       # 48 B10: they never sign
        out["status"] = ("copy_later" if s.request.status != "completed" else
                         "copy_sent" if s.employee_id or (s.request.signer_download and (s.phone or s.email)) else "copy_kept")
    if full:
        out.update(phone=s.phone, email=s.email, language=s.language, verified_by=s.verified_by,
                   notified_at=s.notified_at.isoformat() if s.notified_at else None,
                   reminded_at=s.reminded_at.isoformat() if s.reminded_at else None, ip=s.ip)
    return out


def view(r: SignRequest, full: bool = False) -> dict:
    out = {"id": r.id, "number": r.number, "title": r.title, "kind": r.kind, "kind_label": KIND_LABELS.get(r.kind, r.kind),
           "source": r.source, "status": r.status, "order": r.order, "pages": r.pages,
           "sent_at": r.sent_at.isoformat() if r.sent_at else None,
           "expires_at": r.expires_at.isoformat() if r.expires_at else None,
           "completed_at": r.completed_at.isoformat() if r.completed_at else None,
           "created_at": r.created_at.isoformat() if r.created_at else None,
           "created_by": r.creator.name if r.creator else None, "batch": r.batch,
           "signers": [signer_view(s, full) for s in r.signers if full or s.status != "replaced"],
           "signed": sum(1 for s in signing(r) if s.status == "signed"), "to_sign": len(signing(r))}
    if full:
        out.update(entity_id=r.entity_id, template_id=r.template_id, template_version=r.template_version,
                   signer_fields=r.signer_fields or [],                    # Phase 5: the signer fills these, not HR
                   starter=r.starter, html=r.html if r.status == "draft" else None, fields=r.fields or {},
                   field_names=fields_in(r.html) if r.source == "template" else [],
                   spots=spots_in(r.html) if r.source == "template" else [],
                   original_name=r.original_name, has_estamp=bool(r.estamp_file), message=r.message,
                   expires_in_days=r.expires_days, signer_download=r.signer_download,
                   doc_sha256=r.doc_sha256, final_sha256=r.final_sha256, sealed=r.sealed,
                   cancel_reason=r.cancel_reason,
                   events=[{"kind": ev.kind, "at": ev.at.isoformat(), "signer_id": ev.signer_id, "detail": ev.detail,
                            "ip": ev.ip} for ev in r.events])
    return out
