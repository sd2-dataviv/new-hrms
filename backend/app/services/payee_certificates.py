"""
Roadmap 28 H: contractors' and freelancers' TDS certificates, as TRACES makes them each quarter (Form 131 from tax
year 2026-27, Form 16A before). HR uploads TRACES' zip; each PDF is matched to a payee by the PAN in its file name
(or by hand) and emailed to the payee with a link that works for LINK_DAYS days (payees have no login).
"""
from __future__ import annotations

import hashlib
import hmac
import os
import threading
from datetime import datetime, timedelta, timezone
from html import escape

from fastapi import HTTPException
import jwt
from jwt import PyJWTError as JWTError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.dues import TdsCertificate
from app.models.employee import Employee
from app.models.payee import Payee
from app.services import central_settings
from app.services import tds_certificates as salary

LINK_DAYS = 30
PURPOSE = "payee_tds_certificate"


def form_for(tax_year: int) -> str:
    return "131" if tax_year >= 2026 else "16A"


def _check(tax_year: int, quarter: int) -> None:
    if not 2000 <= tax_year <= 2100:
        raise salary._err(["tax_year"], "The tax year (its first year, e.g. 2026 for 2026-27)")
    if quarter not in (1, 2, 3, 4):
        raise salary._err(["quarter"], "Quarter 1 to 4")


def _current(db: Session, payee_id: int, tax_year: int, quarter: int) -> TdsCertificate | None:
    return (db.query(TdsCertificate).filter(TdsCertificate.payee_id == payee_id, TdsCertificate.tax_year == tax_year,
                                            TdsCertificate.quarter == quarter,
                                            TdsCertificate.status.in_(("uploaded", "published", "unpublished")))
            .order_by(TdsCertificate.version.desc()).first())


def _take_over(db: Session, cert: TdsCertificate) -> None:
    old = _current(db, cert.payee_id, cert.tax_year, cert.quarter)
    if old is not None and old.id != cert.id:
        old.status = "replaced"
        cert.version = old.version + 1


def upload(db: Session, hr: Employee, tax_year: int, quarter: int, file_name: str, data: bytes,
           entity_id: int | None = None, request=None) -> dict:
    _check(tax_year, quarter)
    pans: dict[str, int] = {}
    for p in db.query(Payee).filter(Payee.pan.isnot(None)):
        pans.setdefault(p.pan.upper(), p.id)
    known = {c.sha256 for c in db.query(TdsCertificate.sha256).filter(TdsCertificate.tax_year == tax_year,
                                                                       TdsCertificate.quarter == quarter)}
    matched = unmatched = unsigned = 0
    skipped = []
    for name, raw in salary.pdfs_in(file_name, data):
        sha = hashlib.sha256(raw).hexdigest()
        if sha in known:
            skipped.append(name)
            continue
        known.add(sha)
        m = salary.PAN_IN_NAME.search(os.path.splitext(name)[0].upper())
        pan = m.group(1) if m else None
        path = os.path.join(salary.store_dir(), f"{tax_year}q{quarter}_{sha[:16]}.pdf")
        from app.services import filestore            # 28 O: encrypted at rest
        filestore.write(path, raw)
        cert = TdsCertificate(payee_id=pans.get(pan) if pan else None, quarter=quarter, entity_id=entity_id,
                              tax_year=tax_year, form=form_for(tax_year), file_name=name[:200], file_path=path,
                              sha256=sha, pan_in_name=pan, signed=salary.is_signed(raw), status="uploaded",
                              uploaded_by=hr.id)
        db.add(cert)
        db.flush()
        if cert.payee_id:
            _take_over(db, cert)
            matched += 1
        else:
            unmatched += 1
        unsigned += 0 if cert.signed else 1
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "payee_certificates_uploaded", hr.id, {"tax_year": tax_year, "quarter": quarter, "file": file_name,
                                                          "matched": matched, "unmatched": unmatched},
               request=request, resource_type="tax")
    return {"matched": matched, "unmatched": unmatched, "skipped_same_file": skipped, "unsigned": unsigned,
            "form": form_for(tax_year)}


def view(c: TdsCertificate, p: Payee | None) -> dict:
    return {"id": c.id, "payee_id": c.payee_id, "name": p.name if p else None, "email": p.email if p else None,
            "tax_year": c.tax_year, "year": salary.label(c.tax_year), "quarter": c.quarter, "form": c.form,
            "file_name": c.file_name, "pan_in_name": c.pan_in_name, "signed": c.signed, "version": c.version,
            "status": c.status, "uploaded_at": c.uploaded_at.isoformat() if c.uploaded_at else None,
            "published_at": c.published_at.isoformat() if c.published_at else None, "downloads": c.downloads}


def listing(db: Session, tax_year: int, quarter: int) -> dict:
    """Uploaded certificates, and payees with TDS in the quarter but no certificate."""
    from app.services import payee_tds
    _check(tax_year, quarter)
    certs = (db.query(TdsCertificate).filter(TdsCertificate.tax_year == tax_year, TdsCertificate.quarter == quarter,
                                             TdsCertificate.status != "replaced")
             .order_by(TdsCertificate.uploaded_at.desc()).all())
    payees = {p.id: p for p in db.query(Payee).filter(Payee.id.in_({c.payee_id for c in certs if c.payee_id} or [-1]))}
    have = {c.payee_id for c in certs if c.payee_id}
    tds: dict[str, float] = {}
    for b in payee_tds.return_rows(db, tax_year, quarter)["bills"]:
        if b["tds"] > 0:
            tds[b["pan"] or b["payee"]] = round(tds.get(b["pan"] or b["payee"], 0) + b["tds"], 2)
    missing = []
    for p in db.query(Payee).filter(Payee.pan.in_(list(tds) or ["-"])):
        if p.id not in have:
            missing.append({"payee_id": p.id, "name": p.name, "tds": tds.get(p.pan, 0)})
    rows = [view(c, payees.get(c.payee_id)) for c in certs]
    return {"tax_year": tax_year, "year": salary.label(tax_year), "quarter": quarter, "form": form_for(tax_year),
            "certificates": rows, "missing": sorted(missing, key=lambda m: m["name"].lower()),
            "counts": {"sent": sum(1 for r in rows if r["status"] == "published"),
                       "to_send": sum(1 for r in rows if r["status"] in ("uploaded", "unpublished") and r["payee_id"]),
                       "unmatched": sum(1 for r in rows if not r["payee_id"]), "missing": len(missing)}}


def match(db: Session, hr: Employee, cert: TdsCertificate, payee_id: int, request=None) -> dict:
    p = db.get(Payee, payee_id)
    if p is None:
        raise salary._err(["payee_id"], "That payee was not found")
    if cert.pan_in_name and p.pan and cert.pan_in_name != p.pan.upper():
        raise salary._err(["payee_id"], f"The file is for PAN {cert.pan_in_name}; {p.name}'s PAN is {p.pan.upper()}")
    cert.payee_id = p.id
    _take_over(db, cert)
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "payee_certificate_matched", hr.id, {"certificate_id": cert.id, "payee_id": p.id},
               request=request, resource_type="tax")
    return view(cert, p)


def link_token(cert: TdsCertificate, now: datetime | None = None) -> str:
    exp = (now or datetime.now(timezone.utc)) + timedelta(days=LINK_DAYS)
    return jwt.encode({"p": PURPOSE, "c": cert.id, "s": cert.sha256[:16], "exp": exp}, settings.SECRET_KEY,
                      algorithm=settings.ALGORITHM)


def _email_html(p: Payee, c: TdsCertificate, url: str, company: str) -> str:
    return (f"<p>Dear {escape(p.name)},</p><p>Your TDS certificate (Form {escape(c.form)}) for quarter {c.quarter} of "
            f"{salary.label(c.tax_year)} from {escape(company)} is ready.</p>"
            f"<p><a href=\"{escape(url, quote=True)}\">Open the certificate</a></p>"
            f"<p>The page asks for your PAN. This link works for {LINK_DAYS} days.</p>")


def send(db: Session, hr: Employee, tax_year: int, quarter: int, ids: list[int] | None, base: str | None,
         request=None) -> dict:
    """Email each matched certificate to its payee (one link each); certificates with no payee email are left."""
    from app.services.alert_service import _send_email
    from app.services.password_links import email_ready
    _check(tax_year, quarter)
    if not base:
        raise HTTPException(409, "Set PUBLIC_APP_URL (the app's address) so the email can carry a link")
    if not email_ready():
        raise HTTPException(409, "Email is not set up (SMTP): the certificates can't be sent")
    q = db.query(TdsCertificate).filter(TdsCertificate.tax_year == tax_year, TdsCertificate.quarter == quarter,
                                        TdsCertificate.payee_id.isnot(None),
                                        TdsCertificate.status.in_(("uploaded", "unpublished", "published")))
    if ids:
        q = q.filter(TdsCertificate.id.in_(ids))
    company = central_settings.smtp(db)["from_name"] or "us"
    sent, no_email, mails = 0, [], []
    now = datetime.utcnow()
    for c in q.all():
        p = db.get(Payee, c.payee_id)
        if p is None or not p.email:
            no_email.append(p.name if p else str(c.id))
            continue
        url = f"{base.rstrip('/')}/api/public/payee-certificates/{link_token(c)}"
        mails.append((p.email, f"TDS certificate Form {c.form} Q{c.quarter} {salary.label(c.tax_year)}",
                      _email_html(p, c, url, company)))
        c.status, c.published_by, c.published_at, c.unpublish_reason = "published", hr.id, now, None
        sent += 1
    db.commit()

    def work():
        for to, subject, body in mails:
            _send_email(to, subject, body)
    if mails:
        threading.Thread(target=work, daemon=True).start()
    from app.services.audit_service import log_action
    log_action(db, "payee_certificates_sent", hr.id, {"tax_year": tax_year, "quarter": quarter, "count": sent},
               request=request, resource_type="tax")
    return {"sent": sent, "no_email": no_email}


def open_link(db: Session, token: str) -> TdsCertificate:
    """The certificate a payee's link points to: valid, not expired, still sent (not withdrawn or replaced)."""
    try:
        data = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        raise HTTPException(404, "This link has expired or is not valid: ask the company for a new one") from None
    if data.get("p") != PURPOSE:
        raise HTTPException(404, "This link is not valid")
    c = db.get(TdsCertificate, int(data.get("c") or 0))
    if c is None or c.payee_id is None or c.status != "published" or c.sha256[:16] != data.get("s"):
        raise HTTPException(404, "This certificate is no longer available: ask the company for a new link")
    if not os.path.exists(c.file_path):
        raise HTTPException(404, "The file is missing: ask the company to send it again")
    return c


def take(db: Session, token: str, pan: str) -> TdsCertificate:
    """48: the link alone opens nothing; the payee's PAN does."""
    c = open_link(db, token)
    p = db.get(Payee, c.payee_id)
    want = ((p.pan if p else None) or c.pan_in_name or "").strip().upper()
    if not want:
        raise HTTPException(409, "The company has no PAN for you: ask them to add it and send the link again")
    if not hmac.compare_digest(want.encode(), (pan or "").strip().upper().encode()):
        raise HTTPException(403, "That is not the PAN on this certificate")
    c.downloads = (c.downloads or 0) + 1
    db.commit()
    return c


def page(message: str = "", form: bool = True) -> str:
    """The page behind the emailed link."""
    body = ("<form method='post'><label for='pan'>Your PAN</label><input id='pan' name='pan' maxlength='10' required "
            "autocomplete='off' autofocus><button>Download Certificate</button></form>") if form else ""
    note = f"<p class='err' role='alert'>{escape(message)}</p>" if message else ""
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'><title>TDS Certificate</title>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'><meta name='robots' content='noindex'>"
            "<meta name='referrer' content='no-referrer'><style>body{font:16px system-ui,sans-serif;max-width:360px;"
            "margin:12vh auto;padding:0 20px;color:#1f2937}label{display:block;margin-bottom:6px}input{width:100%;"
            "box-sizing:border-box;padding:10px;font:inherit;text-transform:uppercase;border:1px solid #6b7280;"
            "border-radius:8px}button{margin-top:14px;width:100%;padding:11px;font:inherit;border:0;border-radius:8px;"
            "background:#1d4ed8;color:#fff}.err{color:#b91c1c}</style></head><body><h1 style='font-size:22px'>"
            f"TDS Certificate</h1>{note}{body}</body></html>")
