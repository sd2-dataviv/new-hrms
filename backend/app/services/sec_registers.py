"""Roadmap 35 B5: the ISMS registers (vendors, risks, corrective actions, audits / reviews).

Group HR edits; the auditor HR role reads. Files (a DPA, an audit report) are stored encrypted. Every change is
audit-logged by the router.
"""
import csv
import io
import os
import uuid
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.security_controls import (ACTION_SOURCES, ACTION_STATUSES, REVIEW_KINDS, REVIEW_LABELS, TREATMENTS,
                                          VENDOR_RISKS, SecAction, SecReview, SecRisk, SecVendor)
from app.services import controls

FILES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "security")
MAX_FILE = 15 * 1024 * 1024
FILE_TYPES = {".pdf", ".docx", ".xlsx", ".png", ".jpg", ".jpeg", ".txt", ".csv", ".zip", ".json", ".html", ".md"}
MODELS = {"vendors": SecVendor, "risks": SecRisk, "actions": SecAction, "reviews": SecReview}


def _err(field: str, msg: str):
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _text(v, n: int) -> str | None:
    v = (v or "").strip() if isinstance(v, str) else v
    return (str(v)[:n] or None) if v else None


def _day(v, field: str) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise _err(field, "A date as YYYY-MM-DD")


def _iso(d):
    return controls._iso(d)


def _who(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    return {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_(ids or [-1]))}


def _owner(db: Session, v) -> int | None:
    if v in (None, ""):
        return None
    e = db.get(Employee, int(v))
    if e is None:
        raise _err("owner_id", "No such person")
    return e.id


# ─────────────────────────────────────────────────────────────── views

def score(r: SecRisk) -> dict:
    inh = r.likelihood * r.impact
    res = (r.residual_likelihood or r.likelihood) * (r.residual_impact or r.impact)
    level = lambda n: "high" if n >= 15 else "medium" if n >= 8 else "low"  # noqa: E731
    return {"inherent": inh, "inherent_level": level(inh), "residual": res, "residual_level": level(res)}


def view(db: Session, kind: str, row, names: dict) -> dict:
    today = datetime.utcnow().date()
    if kind == "vendors":
        return {"id": row.id, "name": row.name, "service": row.service, "data_shared": row.data_shared,
                "dpa_signed_on": _iso(row.dpa_signed_on), "certificates": row.certificates,
                "cert_expires_on": _iso(row.cert_expires_on), "risk": row.risk, "owner_id": row.owner_id,
                "owner": names.get(row.owner_id), "review_due": _iso(row.review_due),
                "last_reviewed_on": _iso(row.last_reviewed_on), "notes": row.notes, "is_active": row.is_active,
                "file": row.file_name, "late": bool(row.review_due and row.review_due < today),
                "no_dpa": bool(row.data_shared and not row.dpa_signed_on),
                "cert_expired": bool(row.cert_expires_on and row.cert_expires_on < today)}
    if kind == "risks":
        return {"id": row.id, "ref": row.ref, "title": row.title, "description": row.description, "asset": row.asset,
                "likelihood": row.likelihood, "impact": row.impact, "treatment": row.treatment,
                "controls": row.controls, "owner_id": row.owner_id, "owner": names.get(row.owner_id),
                "residual_likelihood": row.residual_likelihood, "residual_impact": row.residual_impact,
                "accepted_by": names.get(row.accepted_by), "accepted_at": _iso(row.accepted_at),
                "review_due": _iso(row.review_due), "status": row.status, **score(row),
                "late": bool(row.review_due and row.review_due < today)}
    if kind == "actions":
        return {"id": row.id, "title": row.title, "source": row.source, "source_ref": row.source_ref,
                "owner_id": row.owner_id, "owner": names.get(row.owner_id), "due_on": _iso(row.due_on),
                "status": row.status, "evidence": row.evidence, "closed_by": names.get(row.closed_by),
                "closed_at": _iso(row.closed_at), "late": bool(row.status == "open" and row.due_on and row.due_on < today)}
    return {"id": row.id, "kind": row.kind, "kind_label": REVIEW_LABELS.get(row.kind, row.kind),
            "held_on": _iso(row.held_on), "scope": row.scope, "done_by": row.done_by, "summary": row.summary,
            "findings_open": row.findings_open, "file": row.file_name, "by": names.get(row.created_by)}


def listing(db: Session, user: Employee, kind: str) -> list[dict]:
    controls.ensure_view(db, user)
    M = _model(kind)
    order = {"vendors": (SecVendor.is_active.desc(), SecVendor.name), "risks": (SecRisk.status.desc(), SecRisk.ref, SecRisk.id),
             "actions": (SecAction.status.desc(), SecAction.due_on), "reviews": (SecReview.held_on.desc(),)}[kind]
    rows = db.query(M).order_by(*order).limit(2000).all()
    ids = set()
    for r in rows:
        ids |= {getattr(r, f, None) for f in ("owner_id", "accepted_by", "closed_by", "created_by")}
    names = _who(db, ids)
    return [view(db, kind, r, names) for r in rows]


def _model(kind: str):
    if kind not in MODELS:
        raise HTTPException(404, "Not found")
    return MODELS[kind]


def get(db: Session, kind: str, rid: int):
    r = db.get(_model(kind), rid)
    if r is None:
        raise HTTPException(404, "Not found")
    return r


# ─────────────────────────────────────────────────────────────── saving

def save(db: Session, user: Employee, kind: str, d: dict, row=None):
    controls.ensure_edit(db, user)
    M = _model(kind)
    new = row is None
    if new:
        row = M(created_by=user.id)
    has = lambda k: k in d  # noqa: E731
    if kind == "vendors":
        if new or has("name"):
            row.name = _text(d.get("name"), 150) or (None if new else row.name)
            if not row.name:
                raise _err("name", "Name the vendor")
        if new or has("service"):
            row.service = _text(d.get("service"), 200) or (None if new else row.service)
            if not row.service:
                raise _err("service", "What do they do for you?")
        for k, n in (("data_shared", 300), ("certificates", 200)):
            if has(k):
                setattr(row, k, _text(d.get(k), n))
        if has("notes"):
            row.notes = _text(d.get("notes"), 4000)
        for k in ("dpa_signed_on", "cert_expires_on", "review_due", "last_reviewed_on"):
            if has(k):
                setattr(row, k, _day(d.get(k), k))
        if has("risk"):
            if d["risk"] not in VENDOR_RISKS:
                raise _err("risk", "low, medium or high")
            row.risk = d["risk"]
        if has("owner_id"):
            row.owner_id = _owner(db, d.get("owner_id"))
        if has("is_active") and d["is_active"] is not None:
            row.is_active = bool(d["is_active"])
        if new and row.review_due is None:
            row.review_due = datetime.utcnow().date() + timedelta(days=365)
    elif kind == "risks":
        if new or has("title"):
            row.title = _text(d.get("title"), 200) or (None if new else row.title)
            if not row.title:
                raise _err("title", "Name the risk")
        for k, n in (("ref", 20), ("asset", 150)):
            if has(k):
                setattr(row, k, _text(d.get(k), n))
        for k in ("description", "controls"):
            if has(k):
                setattr(row, k, _text(d.get(k), 4000))
        for k in ("likelihood", "impact", "residual_likelihood", "residual_impact"):
            if has(k):
                v = d.get(k)
                if v in (None, "") and k.startswith("residual"):
                    setattr(row, k, None)
                    continue
                if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 5:
                    raise _err(k, "1 to 5")
                setattr(row, k, v)
        if has("treatment"):
            if d["treatment"] not in TREATMENTS:
                raise _err("treatment", "reduce, accept, transfer or avoid")
            row.treatment = d["treatment"]
        if has("owner_id"):
            row.owner_id = _owner(db, d.get("owner_id"))
        if has("review_due"):
            row.review_due = _day(d.get("review_due"), "review_due")
        if has("status"):
            if d["status"] not in ("open", "closed"):
                raise _err("status", "open or closed")
            row.status = d["status"]
        if d.get("accept"):
            # management accepts the residual risk: by whom and when is kept
            row.accepted_by, row.accepted_at = user.id, datetime.utcnow()
        if new and row.review_due is None:
            row.review_due = datetime.utcnow().date() + timedelta(days=365)
    elif kind == "actions":
        if new or has("title"):
            row.title = _text(d.get("title"), 200) or (None if new else row.title)
            if not row.title:
                raise _err("title", "What must be done?")
        if has("source"):
            if d["source"] not in ACTION_SOURCES:
                raise _err("source", "Unknown source")
            row.source = d["source"]
        if has("source_ref"):
            row.source_ref = _text(d.get("source_ref"), 100)
        if has("owner_id"):
            row.owner_id = _owner(db, d.get("owner_id"))
        if has("due_on"):
            row.due_on = _day(d.get("due_on"), "due_on")
        if has("evidence"):
            row.evidence = _text(d.get("evidence"), 4000)
        if has("status"):
            if d["status"] not in ACTION_STATUSES:
                raise _err("status", "open, done or cancelled")
            if d["status"] == "done" and not (row.evidence or "").strip():
                raise _err("evidence", "Say how it was done before closing it")
            if d["status"] != "open" and row.status == "open":
                row.closed_by, row.closed_at = user.id, datetime.utcnow()
            elif d["status"] == "open":
                row.closed_by = row.closed_at = None
            row.status = d["status"]
    else:
        if new or has("kind"):
            if d.get("kind") not in REVIEW_KINDS:
                raise _err("kind", "Internal audit, management review, penetration test, scan or exercise")
            row.kind = d["kind"]
        if new or has("held_on"):
            row.held_on = _day(d.get("held_on"), "held_on")
            if row.held_on is None:
                raise _err("held_on", "When was it held?")
            if row.held_on > datetime.utcnow().date():
                raise _err("held_on", "Not in the future")
        for k, n in (("scope", 300), ("done_by", 150)):
            if has(k):
                setattr(row, k, _text(d.get(k), n))
        if has("summary"):
            row.summary = _text(d.get("summary"), 8000)
        if has("findings_open"):
            v = d.get("findings_open") or 0
            if not isinstance(v, int) or v < 0:
                raise _err("findings_open", "A number, 0 or more")
            row.findings_open = v
    if new:
        db.add(row)
    db.commit()
    return row


def attach(db: Session, user: Employee, kind: str, row, name: str, data: bytes):
    controls.ensure_edit(db, user)
    if kind not in ("vendors", "reviews"):
        raise HTTPException(404, "Not found")
    ext = os.path.splitext(name or "")[1].lower()
    if ext not in FILE_TYPES:
        raise _err("file", "PDF, Word, Excel, an image, text, CSV, JSON, HTML or ZIP")
    if not data or len(data) > MAX_FILE:
        raise _err("file", "Up to 15 MB")
    from app.services import filestore
    path = os.path.join(FILES_DIR, f"{kind}-{row.id}-{uuid.uuid4().hex}{ext}")
    filestore.write(path, data)
    old = row.file_stored
    row.file_stored, row.file_name = os.path.basename(path), os.path.basename(name)[:160]
    db.commit()
    if old and old != row.file_stored:
        try:
            os.remove(os.path.join(FILES_DIR, old))
        except OSError:
            pass
    return row


def file_path(row) -> str:
    if not row.file_stored:
        raise HTTPException(404, "No file")
    return os.path.join(FILES_DIR, os.path.basename(row.file_stored))


def import_risks(db: Session, user: Employee, data: bytes) -> dict:
    """The risk register CSV (docs/compliance/RISK_REGISTER.csv layout); a row whose ref exists is updated."""
    controls.ensure_edit(db, user)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise _err("file", "A UTF-8 CSV")
    added = changed = 0
    errors = []
    for i, r in enumerate(csv.DictReader(io.StringIO(text)), start=2):
        try:
            title = (r.get("risk") or r.get("title") or "").strip()
            if not title:
                continue
            num = lambda k: int(r[k]) if (r.get(k) or "").strip() else None  # noqa: E731
            ref = (r.get("id") or r.get("ref") or "").strip()[:20] or None
            row = db.query(SecRisk).filter(SecRisk.ref == ref).first() if ref else None
            d = {"ref": ref, "title": title, "asset": r.get("asset"), "likelihood": num("likelihood_1_5") or 3,
                 "impact": num("impact_1_5") or 3, "residual_likelihood": num("residual_likelihood"),
                 "residual_impact": num("residual_impact"),
                 "treatment": (r.get("treatment") or "reduce").strip().lower() or "reduce",
                 "controls": "; ".join(x for x in ((r.get("controls_in_the_hrms") or "").strip(),
                                                   (r.get("company_actions") or "").strip()) if x),
                 "description": (f"Owner: {r['owner']}. " if r.get("owner") else "")
                                + (f"SoA: {r['soa_ids']}" if r.get("soa_ids") else "")}
            save(db, user, "risks", d, row)
            if row is None:
                added += 1
            else:
                changed += 1
        except HTTPException as e:
            db.rollback()
            errors.append({"line": i, "error": str(e.detail)[:200]})
        except (ValueError, KeyError) as e:
            db.rollback()
            errors.append({"line": i, "error": str(e)[:200]})
    return {"added": added, "changed": changed, "errors": errors}
