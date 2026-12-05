"""
Roadmap 26 C: salary TDS certificates as TRACES makes them: Form 130 from tax year 2026-27 (Income-tax Act 2025,
section 395(4)(b), Rule 215), Form 16 before. The app does not make the certificate: HR downloads it from TRACES
(signed there with the DSC, at their option) and uploads it here; the app matches, checks, publishes and keeps it.

  upload(zip | pdf) -> matched by the PAN in the file name / unmatched;  match / publish / unpublish
  listing (with our TDS figures, the missing list) / mine / open_file / remind
"""
from __future__ import annotations

import calendar
import hashlib
import io
import os
import re
import zipfile
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.compliance import EmployeeStatutory
from app.models.dues import TdsCertificate
from app.models.employee import Employee
from app.models.payroll import PayrollRecord

MAX_PDF = 5 * 1024 * 1024
MAX_FILES = 5000
MAX_TOTAL = 500 * 1024 * 1024
PAN_IN_NAME = re.compile(r"(?<![A-Z])([A-Z]{5}[0-9]{4}[A-Z])(?![A-Z0-9])")


def _err(loc: list, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"}])


def today() -> date:
    return date.today()


def form_for(tax_year: int) -> str:
    return "130" if tax_year >= 2026 else "16"


def label(tax_year: int) -> str:
    return f"{tax_year}-{str(tax_year + 1)[-2:]}"


def store_dir() -> str:
    from app.routers.employees import EMPLOYEE_DOCS_DIR
    d = os.path.join(EMPLOYEE_DOCS_DIR, "_tds_certificates")
    os.makedirs(d, exist_ok=True)
    return d


def is_signed(data: bytes) -> bool:
    """A PDF digital signature is present (a signature field with a byte range); not verified against a CA."""
    return b"/ByteRange" in data and (b"/Sig" in data or b"/Type /Sig" in data or b"/Type/Sig" in data)


def pdfs_in(file_name: str, data: bytes) -> list[tuple[str, bytes]]:
    """[(file name, bytes)] from one PDF or a zip of PDFs, opened safely: PDFs only, names without folders,
    size and count limits (a zip bomb or path trick is refused)."""
    name = os.path.basename(file_name or "").strip() or "certificate.pdf"
    if data[:4] == b"%PDF":
        if len(data) > MAX_PDF:
            raise HTTPException(413, f"{name} is larger than 5 MB")
        return [(name, data)]
    if data[:2] != b"PK":
        raise HTTPException(400, "Upload TRACES' zip of certificates, or a PDF")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise HTTPException(400, "That zip can't be opened") from None
    out, total = [], 0
    infos = [i for i in z.infolist() if not i.is_dir()]
    if len(infos) > MAX_FILES:
        raise HTTPException(413, f"More than {MAX_FILES} files in one zip")
    for i in infos:
        base = os.path.basename(i.filename.replace("\\", "/"))
        if not base.lower().endswith(".pdf"):
            continue
        if i.file_size > MAX_PDF:
            raise HTTPException(413, f"{base} is larger than 5 MB")
        total += i.file_size
        if total > MAX_TOTAL:
            raise HTTPException(413, "The zip is larger than 500 MB unpacked")
        raw = z.read(i)
        if raw[:4] != b"%PDF":
            continue
        out.append((base, raw))
    if not out:
        raise HTTPException(400, "No PDF certificates in that zip")
    return out


def _pan_index(db: Session) -> dict[str, int]:
    """PAN -> employee id, within this HR's companies (leavers included: they get certificates too)."""
    ids = {e.id for e in db.query(Employee.id)}
    return {s.pan.upper(): s.employee_id for s in db.query(EmployeeStatutory).filter(EmployeeStatutory.pan.isnot(None))
            if s.employee_id in ids and s.pan}


def _current(db: Session, employee_id: int, tax_year: int) -> TdsCertificate | None:
    return (db.query(TdsCertificate).filter(TdsCertificate.employee_id == employee_id,
                                            TdsCertificate.tax_year == tax_year,
                                            TdsCertificate.status.in_(("uploaded", "published", "unpublished")))
            .order_by(TdsCertificate.version.desc()).first())


def _take_over(db: Session, cert: TdsCertificate) -> None:
    """The newest certificate for a person and year: the earlier one is kept as "replaced"."""
    old = _current(db, cert.employee_id, cert.tax_year)
    if old is not None and old.id != cert.id:
        old.status = "replaced"
        cert.version = old.version + 1


def upload(db: Session, hr: Employee, tax_year: int, file_name: str, data: bytes, entity_id: int | None = None,
           request=None) -> dict:
    if not 2000 <= tax_year <= 2100:
        raise _err(["tax_year"], "The tax year (its first year, e.g. 2026 for 2026-27)")
    pans = _pan_index(db)
    known = {c.sha256 for c in db.query(TdsCertificate.sha256).filter(TdsCertificate.tax_year == tax_year,
                                                                       TdsCertificate.quarter.is_(None))}
    matched, unmatched, skipped, unsigned = [], [], [], 0
    for name, raw in pdfs_in(file_name, data):
        sha = hashlib.sha256(raw).hexdigest()
        if sha in known:
            skipped.append(name)
            continue
        known.add(sha)
        m = PAN_IN_NAME.search(os.path.splitext(name)[0].upper())
        pan = m.group(1) if m else None
        path = os.path.join(store_dir(), f"{tax_year}_{sha[:16]}.pdf")
        from app.services import filestore            # 28 O: encrypted at rest
        filestore.write(path, raw)
        cert = TdsCertificate(employee_id=pans.get(pan) if pan else None, entity_id=entity_id, tax_year=tax_year,
                              form=form_for(tax_year), file_name=name[:200], file_path=path, sha256=sha,
                              pan_in_name=pan, signed=is_signed(raw), status="uploaded", uploaded_by=hr.id)
        db.add(cert)
        db.flush()
        if cert.employee_id:
            _take_over(db, cert)
            matched.append(cert.id)
        else:
            unmatched.append(cert.id)
        unsigned += 0 if cert.signed else 1
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "tds_certificates_uploaded", hr.id, {"tax_year": tax_year, "file": file_name, "matched": len(matched),
                                                        "unmatched": len(unmatched), "skipped": len(skipped)},
               request=request, resource_type="tax")
    return {"matched": len(matched), "unmatched": len(unmatched), "skipped_same_file": skipped, "unsigned": unsigned,
            "form": form_for(tax_year)}


def match(db: Session, hr: Employee, cert: TdsCertificate, employee_id: int, request=None) -> dict:
    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    if emp is None:
        raise _err(["employee_id"], "That person was not found")
    st = db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id == emp.id).first()
    pan = (st.pan or "").upper() if st else ""
    if cert.pan_in_name and pan and cert.pan_in_name != pan:
        raise _err(["employee_id"], f"The file is for PAN {cert.pan_in_name}; {emp.name}'s PAN is {pan}")
    cert.employee_id = emp.id
    _take_over(db, cert)
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "tds_certificate_matched", hr.id, {"certificate_id": cert.id, "employee_id": emp.id},
               request=request, resource_type="tax")
    return view(cert)


def publish(db: Session, hr: Employee, tax_year: int, ids: list[int] | None, request=None) -> dict:
    """HR publishes after checking (decision 3): the person sees it and is told."""
    from app.services import messaging
    from app.services.notification_service import notify
    q = db.query(TdsCertificate).filter(TdsCertificate.tax_year == tax_year, TdsCertificate.employee_id.isnot(None),
                                        TdsCertificate.status.in_(("uploaded", "unpublished")))
    if ids:
        q = q.filter(TdsCertificate.id.in_(ids))
    done = 0
    now = datetime.utcnow()
    for c in q.all():
        if c.employee_id == hr.id:
            continue                                         # another HR person publishes your own
        c.status, c.published_by, c.published_at, c.unpublish_reason = "published", hr.id, now, None
        done += 1
        form, year = f"Form {c.form}", label(c.tax_year)
        notify(db, c.employee_id, title=f"Your {form} for {year} is ready",
               message=f"Your TDS certificate ({form}) for {year} is in My Tax.", category="payroll", link="/tax",
               event="certificate_ready", params={"form": form, "year": year})
        emp = c.employee
        messaging.notify_employee(db, emp, "certificate_ready", name=(emp.name or "").split(" ")[0], form=form,
                                  year=year)
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "tds_certificates_published", hr.id, {"tax_year": tax_year, "count": done}, request=request,
               resource_type="tax")
    return {"published": done}


def unpublish(db: Session, hr: Employee, cert: TdsCertificate, reason: str | None, request=None) -> dict:
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise _err(["reason"], "Why (e.g. the wrong file)")
    if cert.status != "published":
        raise HTTPException(409, "It is not published")
    cert.status, cert.unpublish_reason = "unpublished", reason[:300]
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "tds_certificate_unpublished", hr.id, {"certificate_id": cert.id, "reason": reason[:300]},
               request=request, resource_type="tax")
    return view(cert)


# ─────────────────────────────────────────────────────────────── views

def view(c: TdsCertificate) -> dict:
    e = c.employee
    return {"id": c.id, "employee_id": c.employee_id, "name": e.name if e else None,
            "code": e.employee_code if e else None, "tax_year": c.tax_year, "year": label(c.tax_year),
            "form": c.form, "file_name": c.file_name, "pan_in_name": c.pan_in_name, "signed": c.signed,
            "version": c.version, "status": c.status, "uploaded_at": c.uploaded_at.isoformat() if c.uploaded_at else None,
            "published_at": c.published_at.isoformat() if c.published_at else None,
            "unpublish_reason": c.unpublish_reason, "downloads": c.downloads}


def _quarter_of(month: int) -> int:
    return {4: 1, 5: 1, 6: 1, 7: 2, 8: 2, 9: 2, 10: 3, 11: 3, 12: 3, 1: 4, 2: 4, 3: 4}[month]


def our_figures(db: Session, tax_year: int) -> dict[int, dict]:
    """Per person: TDS deducted per quarter (final payslips) and gross; quarters where the company's
    deducted and deposited TDS differ are flagged (from 26 B)."""
    from app.services import statutory_dues
    months = [(tax_year, m) for m in range(4, 13)] + [(tax_year + 1, m) for m in range(1, 4)]
    keys = [y * 100 + m for y, m in months]
    out: dict[int, dict] = {}
    for r in (db.query(PayrollRecord).filter(PayrollRecord.status == "final",
                                             (PayrollRecord.year * 100 + PayrollRecord.month).in_(keys)).all()):
        if r.employee is None:
            continue
        x = out.setdefault(r.employee_id, {"gross": 0.0, "tds": 0.0, "quarters": {1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0}})
        x["gross"] = round(x["gross"] + float(r.gross_salary or 0), 2)
        x["tds"] = round(x["tds"] + float(r.tds or 0), 2)
        q = _quarter_of(r.month)
        x["quarters"][q] = round(x["quarters"][q] + float(r.tds or 0), 2)
    from app.models.payroll import YtdFigure                 # 28 P: the old payroll's months (a mid-year switch)
    for y in db.query(YtdFigure).filter((YtdFigure.year * 100 + YtdFigure.month).in_(keys)):
        if db.query(PayrollRecord.id).filter(PayrollRecord.employee_id == y.employee_id, PayrollRecord.year == y.year,
                                             PayrollRecord.month == y.month, PayrollRecord.status == "final").first():
            continue
        x = out.setdefault(y.employee_id, {"gross": 0.0, "tds": 0.0, "quarters": {1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0}})
        x["gross"] = round(x["gross"] + float(y.gross or 0), 2)
        x["tds"] = round(x["tds"] + float(y.tds or 0), 2)
        q = _quarter_of(y.month)
        x["quarters"][q] = round(x["quarters"][q] + float(y.tds or 0), 2)
        x["from_old_payroll"] = True
    differ = []
    for q in (1, 2, 3, 4):
        try:
            if abs(statutory_dues.cross_checks(db, tax_year, q)["difference"]) > 0.5:
                differ.append(q)
        except Exception:  # noqa: BLE001  (a quarter with nothing yet)
            continue
    for x in out.values():
        x["quarters_differ"] = [q for q in differ if x["quarters"].get(q)]
    return out


def listing(db: Session, tax_year: int) -> dict:
    certs = (db.query(TdsCertificate).filter(TdsCertificate.tax_year == tax_year, TdsCertificate.status != "replaced",
                                             TdsCertificate.quarter.is_(None))
             .order_by(TdsCertificate.uploaded_at.desc()).all())
    figures = our_figures(db, tax_year)
    have = {c.employee_id for c in certs if c.employee_id and c.status in ("uploaded", "published")}
    names = {e.id: e for e in db.query(Employee).filter(Employee.id.in_(list(figures) or [-1]))}
    missing = [{"employee_id": i, "name": names[i].name, "code": names[i].employee_code, "tds": f["tds"],
                "active": bool(names[i].is_active)}
               for i, f in figures.items() if f["tds"] > 0 and i not in have and i in names]
    rows = []
    for c in certs:
        if c.employee_id is not None and c.employee is None:
            continue                                         # someone outside this HR's companies
        v = view(c)
        v["ours"] = figures.get(c.employee_id) if c.employee_id else None
        rows.append(v)
    return {"tax_year": tax_year, "year": label(tax_year), "form": form_for(tax_year),
            "certificates": rows, "missing": sorted(missing, key=lambda m: m["name"].lower()),
            "counts": {"published": sum(1 for r in rows if r["status"] == "published"),
                       "to_publish": sum(1 for r in rows if r["status"] in ("uploaded", "unpublished") and r["employee_id"]),
                       "unmatched": sum(1 for r in rows if not r["employee_id"]),
                       "unsigned": sum(1 for r in rows if not r["signed"]), "missing": len(missing)}}


def mine(db: Session, emp: Employee) -> list[dict]:
    rows = (db.query(TdsCertificate).filter(TdsCertificate.employee_id == emp.id, TdsCertificate.status == "published")
            .order_by(TdsCertificate.tax_year.desc()).all())
    return [{"id": c.id, "tax_year": c.tax_year, "year": label(c.tax_year), "form": c.form, "signed": c.signed,
             "published_at": c.published_at.isoformat() if c.published_at else None} for c in rows]


def open_file(db: Session, viewer: Employee, cert: TdsCertificate, request=None) -> str:
    """The file's path for its owner (published only) or pay HR; each download counted and logged."""
    from app.core.dependencies import hr_area_allowed
    hr = viewer.role == "admin" and hr_area_allowed(viewer, "pay")
    if not hr and (cert.employee_id != viewer.id or cert.status != "published"):
        raise HTTPException(404, "Certificate not found")
    if not os.path.exists(cert.file_path):
        raise HTTPException(404, "The file is missing: ask HR to upload it again")
    if cert.employee_id == viewer.id:
        cert.downloads = (cert.downloads or 0) + 1
        db.commit()
    from app.services.audit_service import log_action
    log_action(db, "tds_certificate_downloaded", viewer.id, {"certificate_id": cert.id}, request=request,
               resource_type="tax")
    return cert.file_path


def remind(db: Session, on: date | None = None) -> bool:
    """May: upload the certificates for the year just ended. From 15 June: those still missing, daily."""
    from app.core.dependencies import hr_area_allowed
    from app.services import statutory_dues
    from app.services.notification_service import notify
    on = on or today()
    year = on.year - 1                                       # the tax year that ended on 31 March
    s = statutory_dues.settings_of(db)
    key = f"{year}:{'may' if on.month == 5 else on.isoformat()}"
    if on.month == 5:
        if s.get("cert_reminded") == key:
            return False
        text = (f"Download the TDS certificates (Form {form_for(year)}) for {label(year)} from TRACES and upload "
                "them (Tax admin → Certificates) before 15 June.")
    elif (on.month, on.day) >= (6, 15) and on.month <= 7:
        missing = listing(db, year)["counts"]["missing"]
        if not missing or s.get("cert_reminded") == key:
            return False
        text = f"{missing} people still have no Form {form_for(year)} for {label(year)} (due 15 June)."
    else:
        return False
    for e in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True):  # noqa: E712
        if hr_area_allowed(e, "pay"):
            notify(db, e.id, title="TDS certificates", message=text, category="compliance", link="/tax/admin?tab=certs")
    statutory_dues.save_settings(db, {"cert_reminded": key})
    return True
