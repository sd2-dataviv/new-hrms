"""
Phase 14 D: the document vault and policy acknowledgements.

Documents (the existing employee_id_documents, extended):
  add_mine(...)            the person adds a document with a photo or PDF: pending until HR checks it; one of the
                           same kind (and number) is replaced (kept as history, `superseded`); "Other" never is
  attach / verify / reject HR
  can_see(...)             the person; HR; a manager only for a document HR shared with them
  run_daily(...)           expiry reminders 60 and 30 days before and on the day, to the person and HR, each once;
                           §77: review reminders (30 days before and on the day) to HR
  category_settings(...)   §77: per category "restricted by default" and "review every N months", applied to a new
                           document by apply_category_defaults

Policies (the existing hr_policies, extended):
  publish(...)             version + 1 (people in the audience must acknowledge again if require_ack)
  pending_for(user)        published, require_ack, for them, not acknowledged at this version
  acknowledge(...)         "I have read and accept this policy" (time, IP, device)
  status(...) / remind(...)
"""
from __future__ import annotations

import os
import secrets
from datetime import date, datetime, timedelta
from urllib.parse import quote

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.hr_policy import HRPolicy, PolicyAck
from app.models.org import (ID_DOCUMENT_CATEGORY, ID_DOCUMENT_KINDS, ID_DOCUMENT_LABELS, WORK_AUTH_KINDS,
                            EmployeeIdDocument)

FILES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "vault")
MAX_FILE = 8 * 1024 * 1024
TYPES = {"application/pdf": (b"%PDF",), "image/jpeg": (b"\xff\xd8",), "image/png": (b"\x89PNG",), "image/webp": (b"RIFF",)}
REMIND_AT = (60, 30, 0)          # days before the expiry
CATEGORY_LABELS = {"id": "Identity", "permit": "Visa and work permit", "licence": "Licences", "certificate": "Certificates",
                   "medical": "Medical", "other": "Other"}
REVIEW_AT = (30, 0)              # §77: days before the review date
CATEGORY_KEY = "vault_categories"


def category_settings(db: Session) -> dict:
    """§77: {category: {restricted, review_months}} for every category (defaults: not restricted, no review)."""
    import json
    from app.models.app_setting import AppSetting
    row = db.get(AppSetting, CATEGORY_KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    out = {}
    for c in CATEGORY_LABELS:
        s = saved.get(c) if isinstance(saved.get(c), dict) else {}
        out[c] = {"restricted": bool(s.get("restricted")), "review_months": int(s.get("review_months") or 0)}
    return out


def save_category_settings(db: Session, changes: dict) -> dict:
    import json
    from app.models.app_setting import AppSetting
    cur = category_settings(db)
    errs = []
    for c, s in (changes or {}).items():
        if c not in CATEGORY_LABELS or not isinstance(s, dict):
            errs.append({"loc": ["body", c], "msg": "Not a document category", "type": "value_error"})
            continue
        if "restricted" in s:
            if not isinstance(s["restricted"], bool):
                errs.append({"loc": ["body", c, "restricted"], "msg": "true or false", "type": "value_error"})
            else:
                cur[c]["restricted"] = s["restricted"]
        if "review_months" in s:
            v = s["review_months"]
            if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 120:
                errs.append({"loc": ["body", c, "review_months"], "msg": "0 (no review) to 120 months",
                             "type": "value_error"})
            else:
                cur[c]["review_months"] = v
    if errs:
        raise HTTPException(422, errs)
    row = db.get(AppSetting, CATEGORY_KEY)
    if row is None:
        db.add(AppSetting(key=CATEGORY_KEY, value=json.dumps(cur)))
    else:
        row.value = json.dumps(cur)
    db.commit()
    return cur


def _add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(year, month, day)
        except ValueError:
            continue
    return date(year, month, 28)


def review_view(d: EmployeeIdDocument, today: date | None = None) -> dict:
    """§77: the review date and its state (due within 30 days, overdue)."""
    r = getattr(d, "review_date", None)
    if not r:
        return {"review_date": None, "review_state": None}
    left = (r - (today or date.today())).days
    return {"review_date": r.isoformat(), "review_state": "overdue" if left < 0 else "due" if left <= 30 else "ok"}


def apply_category_defaults(db: Session, d: EmployeeIdDocument, settings: dict | None = None) -> EmployeeIdDocument:
    """§77: a new document of a category set "restricted by default" is restricted; one with "review every N months"
    gets its review date (unless one was given)."""
    s = (settings or category_settings(db)).get(ID_DOCUMENT_CATEGORY.get(d.kind, "other"), {})
    if s.get("restricted"):
        d.restricted = True
    if s.get("review_months") and not d.review_date:
        d.review_date = _add_months(date.today(), int(s["review_months"]))
    return d


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _tell(db: Session, ids, title: str, message: str, link: str, by: int | None = None, event: str | None = None,
          params: dict | None = None) -> None:
    from app.services.notification_service import notify
    for pid in {i for i in ids if i}:
        notify(db, pid, title=title, message=message, category="approval", link=link, created_by=by, commit=False,
               event=event, params=params)
    db.commit()


def _whatsapp(db: Session, emp: Employee, text: str) -> None:
    try:
        from app.services import messaging
        messaging.notify_employee(db, emp, "hr_message", message=text)
    except Exception:  # noqa: BLE001
        pass


def _hr_ids(db: Session, not_id: int | None = None) -> list[int]:
    return [h.id for h in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True)  # noqa: E712
            if h.id != not_id]


# ─────────────────────────────────────────────────────────────── files

def _sniff(data: bytes) -> str | None:
    for ctype, magics in TYPES.items():
        if any(data.startswith(m) for m in magics):
            return ctype
    return None


def store(prefix: str, filename: str, data: bytes, pdf_only: bool = False) -> dict:
    if not data:
        raise _err("file", "The file is empty")
    if len(data) > MAX_FILE:
        raise HTTPException(413, "The file is over 8 MB. Take the photo again, or send a smaller PDF.")
    ctype = _sniff(data)
    if ctype is None or (pdf_only and ctype != "application/pdf"):
        raise HTTPException(415, "A PDF, please" if pdf_only else "A photo (JPG, PNG, WebP) or a PDF, please")
    os.makedirs(FILES_DIR, exist_ok=True)
    ext = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}[ctype]
    stored = f"{prefix}-{secrets.token_hex(8)}{ext}"
    from app.services import filestore            # 28 O: encrypted at rest
    filestore.write(os.path.join(FILES_DIR, stored), data)
    return {"stored": stored, "name": (filename or stored)[:120], "type": ctype, "size": len(data)}


def path(stored: str) -> str:
    return os.path.join(FILES_DIR, os.path.basename(stored))


# ─────────────────────────────────────────────────────────────── documents

def blocked(user: Employee, d) -> bool:
    """Phase 5: a restricted document (or joiner file) someone other than its owner may not open."""
    from app.services import field_security
    owner = getattr(d, "employee_id", None)
    return bool(getattr(d, "restricted", False)) and owner != user.id and not field_security.sees_restricted(user)


def refuse_restricted(db: Session, user: Employee, details: dict, request=None):
    """The blocked attempt goes on the record; the answer is a plain 404."""
    from app.services.audit_service import log_failure
    rtype = next((t for t in ("employee", "candidate", "sign_request") if details.get(f"{t}_id")), None)
    log_failure(db, "restricted_document_blocked", user.id, details=details, request=request,
                resource_type=rtype, resource_id=details.get(f"{rtype}_id") if rtype else None)
    raise HTTPException(404, "Document not found")


def can_see(user: Employee, d: EmployeeIdDocument) -> bool:
    if d.employee_id == user.id:
        return True
    if blocked(user, d):
        return False
    return user.role == "admin" or user.id in [int(i) for i in (d.shared_with or [])]


def set_restricted(db: Session, user: Employee, d: EmployeeIdDocument, restricted: bool) -> EmployeeIdDocument:
    """HR who see restricted documents mark one; a restricted document is shared with no manager."""
    from app.services import field_security
    if not field_security.sees_restricted(user):
        raise HTTPException(403, "Only HR who see restricted documents mark them")
    d.restricted = bool(restricted)
    if d.restricted:
        d.shared_with = None
    db.commit()
    return d


def _dates(issue, expiry) -> tuple[date | None, date | None]:
    def p(v, f):
        if v in (None, ""):
            return None
        if isinstance(v, date):
            return v
        try:
            return date.fromisoformat(str(v)[:10])
        except ValueError:
            raise _err(f, "A date, YYYY-MM-DD") from None
    i, e = p(issue, "issue_date"), p(expiry, "expiry_date")
    today = date.today()
    if i and i > today:
        raise _err("issue_date", "Not in the future")
    if i and i < date(1950, 1, 1):
        raise _err("issue_date", "An issue date from 1950 on")
    if e and not (date(1950, 1, 1) <= e <= today + timedelta(days=30 * 366)):
        raise _err("expiry_date", "An expiry date within 30 years from today")
    if i and e and e < i:
        raise _err("expiry_date", "The expiry is before the issue date")
    return i, e


def replaces(new: EmployeeIdDocument, old: EmployeeIdDocument) -> bool:
    """The same kind for the same person (and number, when both have one); "Other" never replaces."""
    return (new.id != old.id and new.employee_id == old.employee_id and new.kind == old.kind and new.kind != "other"
            and (not new.number or not old.number or new.number == old.number))


def add_mine(db: Session, user: Employee, d: dict, filename: str, data: bytes, owed: bool = False,
             owed_prev: int | None = None) -> EmployeeIdDocument:
    kind = d.get("kind")
    if kind not in ID_DOCUMENT_KINDS:
        raise _err("kind", "Choose what document it is")
    number = (str(d.get("number") or "").strip()[:60]) or None
    if number and ("<" in number or ">" in number or not any(ch.isalnum() for ch in number)):
        raise _err("number", "Letters and digits, e.g. P1234567")     # 42: not "@@@" or markup
    country = (str(d.get("issuing_country") or "").strip().upper()[:2]) or None
    if country and len(country) != 2:
        raise _err("issuing_country", "A 2-letter country code, e.g. IN")
    issue, expiry = _dates(d.get("issue_date"), d.get("expiry_date"))
    if kind in WORK_AUTH_KINDS + ("passport", "driving_licence") and not expiry:
        raise _err("expiry_date", f"A {ID_DOCUMENT_LABELS[kind].lower()} has an expiry date: enter it")
    if expiry and expiry < date.today():
        raise _err("expiry_date", "This one has expired: add the renewed one")
    f = store(f"e{user.id}-{kind}", filename, data)
    old = (db.query(EmployeeIdDocument).filter(EmployeeIdDocument.employee_id == user.id, EmployeeIdDocument.kind == kind,
                                               EmployeeIdDocument.superseded == False)  # noqa: E712
           .all())
    for o in old:                                    # the same kind (and number, when both have one): replaced
        if owed:                                     # Phase 5: owed from joining replaces only its own earlier copy
            o.superseded = o.superseded or o.id == owed_prev
        elif kind != "other" and (not number or not o.number or o.number == number):   # 42: "Other" keeps them all
            o.superseded = True
    doc = EmployeeIdDocument(employee_id=user.id, kind=kind, number=number, issuing_country=country, issue_date=issue,
                             expiry_date=expiry, notes=(str(d.get("notes") or "").strip()[:300]) or None,
                             created_by=user.id, status="pending", source="employee", file_stored=f["stored"],
                             file_name=f["name"], file_type=f["type"], file_size=f["size"])
    apply_category_defaults(db, doc)                 # §77
    db.add(doc)
    db.commit()
    from app.services import org_scope
    _tell(db, org_scope.hr_covering(db, user), "Document to check", f"{user.name}: {ID_DOCUMENT_LABELS[kind]}"
          + (f", expires {expiry:%d %b %Y}" if expiry else ""), "/documents/check", user.id)
    return doc


def attach(db: Session, user: Employee, doc: EmployeeIdDocument, filename: str, data: bytes) -> EmployeeIdDocument:
    if user.role != "admin":
        raise HTTPException(403, "HR adds files to staff documents")
    f = store(f"e{doc.employee_id}-{doc.kind}", filename, data)
    doc.file_stored, doc.file_name, doc.file_type, doc.file_size = f["stored"], f["name"], f["type"], f["size"]
    db.commit()
    return doc


def _check_open(doc: EmployeeIdDocument, to: str) -> None:
    """Not a replaced document, and not already in that state (a stale tab or a double click gets a 409)."""
    if doc.superseded:
        raise HTTPException(409, "A newer document replaced this one")
    if doc.status == to:
        raise HTTPException(409, f"This document is already {to}")


def verify(db: Session, user: Employee, doc: EmployeeIdDocument) -> EmployeeIdDocument:
    if user.role != "admin":
        raise HTTPException(403, "HR checks documents")
    if user.id == doc.employee_id:
        raise HTTPException(403, "Another HR person checks your own documents")
    _check_open(doc, "verified")
    doc.status, doc.reject_reason, doc.verified_by, doc.verified_at = "verified", None, user.id, datetime.utcnow()
    for o in _live(db, doc):                         # verified after a rejection: the older one it replaces goes again
        if replaces(doc, o) and o.id < doc.id:
            o.superseded = True
    from app.services import joiner_documents
    joiner_documents.on_vault_check(db, doc)        # Phase 5: an owed document from joining is done
    db.commit()
    _tell(db, [doc.employee_id], "Document checked", f"{ID_DOCUMENT_LABELS[doc.kind]}: verified by HR.", "/my-documents", user.id,
          event="doc_verified", params={"doc_kind": doc.kind})
    return doc


def reject(db: Session, user: Employee, doc: EmployeeIdDocument, reason: str | None) -> EmployeeIdDocument:
    if user.role != "admin":
        raise HTTPException(403, "HR checks documents")
    if user.id == doc.employee_id:
        raise HTTPException(403, "Another HR person checks your own documents")
    _check_open(doc, "rejected")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise _err("reason", "Say what is wrong, so they can send a better one")
    doc.status, doc.reject_reason, doc.verified_by, doc.verified_at = "rejected", reason[:300], user.id, datetime.utcnow()
    _bring_back(db, doc)
    from app.services import joiner_documents
    joiner_documents.on_vault_check(db, doc)        # Phase 5: owed again, with HR's reason
    db.commit()
    label = ID_DOCUMENT_LABELS[doc.kind]
    _tell(db, [doc.employee_id], "Document not accepted", f"{label}: {reason}", "/my-documents", user.id,
          event="doc_rejected", params={"doc_kind": doc.kind, "note": reason})
    _whatsapp(db, doc.employee if hasattr(doc, "employee") else db.get(Employee, doc.employee_id),
              f"HR could not accept your {label.lower()}: {reason}. Please add it again in the app (My documents).")
    return doc


def _live(db: Session, doc: EmployeeIdDocument) -> list[EmployeeIdDocument]:
    return (db.query(EmployeeIdDocument).filter(EmployeeIdDocument.employee_id == doc.employee_id,
                                                EmployeeIdDocument.kind == doc.kind,
                                                EmployeeIdDocument.superseded == False).all())  # noqa: E712


def _bring_back(db: Session, doc: EmployeeIdDocument) -> None:
    """A renewal HR turned down: the one it replaced is current again (it keeps its reminders)."""
    if doc.kind == "other" or any(replaces(doc, o) and o.status != "rejected" for o in _live(db, doc)):
        return
    prev = (db.query(EmployeeIdDocument).filter(EmployeeIdDocument.employee_id == doc.employee_id,
                                                EmployeeIdDocument.kind == doc.kind, EmployeeIdDocument.id < doc.id,
                                                EmployeeIdDocument.superseded == True,  # noqa: E712
                                                EmployeeIdDocument.status != "rejected")
            .order_by(EmployeeIdDocument.id.desc()).all())
    back = next((o for o in prev if replaces(doc, o)), None)
    if back is not None:
        back.superseded = False


def share(db: Session, user: Employee, doc: EmployeeIdDocument, manager_ids: list[int]) -> EmployeeIdDocument:
    if user.role != "admin":
        raise HTTPException(403, "HR shares documents")
    if getattr(doc, "restricted", False) and manager_ids:
        raise HTTPException(409, "A restricted document is not shared with managers")
    ok = []
    for i in manager_ids or []:
        e = db.get(Employee, int(i))
        if e is None or not e.is_active or e.role not in ("manager", "admin"):
            raise _err("manager_ids", f"Only managers can be given a document (#{i})")
        ok.append(e.id)
    doc.shared_with = sorted(set(ok)) or None
    db.commit()
    if ok:
        owner = db.get(Employee, doc.employee_id)
        _tell(db, ok, "Document shared with you", f"{owner.name if owner else ''}: {ID_DOCUMENT_LABELS[doc.kind]}",
              "/my-documents?tab=shared", user.id)
    return doc


def doc_view(d: EmployeeIdDocument, user: Employee, today: date | None = None) -> dict:
    today = today or date.today()
    from app.services import field_security          # Phase 17 C: one rule for the document number
    hidden = blocked(user, d)                         # Phase 5: listed as restricted, nothing more
    full = not hidden and field_security.can_see(None, user, "id_number", d.employee_id)
    own = d.employee_id == user.id                  # §66 phase 6: masked for all but the person; Show is audited
    num = None if hidden else d.number if own else field_security.mask("id_number", d.number)
    left = (d.expiry_date - today).days if d.expiry_date else None
    owner = d.__dict__.get("_owner")
    return {"id": d.id, "employee_id": d.employee_id, "kind": d.kind, "label": ID_DOCUMENT_LABELS.get(d.kind, d.kind),
            "category": ID_DOCUMENT_CATEGORY.get(d.kind, "other"), "number": num, "issuing_country": d.issuing_country,
            "can_reveal": bool(d.number and not own and not hidden
                               and field_security.may_reveal(None, user, "id_number", d.employee_id)),
            "issue_date": d.issue_date.isoformat() if d.issue_date else None,
            "expiry_date": d.expiry_date.isoformat() if d.expiry_date else None, "days_left": left,
            "expiry_state": None if left is None else "expired" if left < 0 else "soon" if left <= 60 else "ok",
            **review_view(d, today),                  # §77
            "status": d.status, "reject_reason": d.reject_reason, "source": d.source, "superseded": d.superseded,
            "verified_at": d.verified_at.isoformat() + "Z" if d.verified_at else None,
            "file": ({"name": d.file_name, "type": d.file_type, "size": d.file_size,
                      "url": f"/api/vault/documents/{d.id}/file"} if d.file_stored and not hidden else None),
            "shared_with": d.shared_with or [] if user.role == "admin" else None,
            "restricted": bool(getattr(d, "restricted", False)), "hidden": hidden,
            "work_authorisation": d.kind in WORK_AUTH_KINDS, "notes": d.notes if full else None,
            "created_at": d.created_at.isoformat() + "Z" if d.created_at else None,
            **({"employee": owner} if owner else {})}


def mine(db: Session, user: Employee) -> dict:
    rows = (db.query(EmployeeIdDocument).filter(EmployeeIdDocument.employee_id == user.id)
            .order_by(EmployeeIdDocument.superseded, EmployeeIdDocument.expiry_date.is_(None),
                      EmployeeIdDocument.expiry_date).all())
    from app.models.document import Document
    letters = (db.query(Document).filter(Document.employee_id == user.id, Document.status == "published")
               .order_by(Document.published_at.desc()).limit(200).all())
    pre = []
    from app.models.candidate import Candidate
    from app.models.preboarding import CandidateFile
    for c in db.query(Candidate).filter(Candidate.employee_id == user.id):
        for f in db.query(CandidateFile).filter(CandidateFile.candidate_id == c.id, CandidateFile.kind != "face"):
            pre.append({"id": f.id, "kind": f.kind, "name": f.name, "type": f.content_type, "size": f.size,
                        "url": f"/api/vault/preboarding/{f.id}"})
    from app.services import joiner_documents
    owed = [joiner_documents.view(r, user) for r in joiner_documents.open_for_employee(db, user)]
    return {"documents": [doc_view(d, user) for d in rows if not d.superseded],
            "history": [doc_view(d, user) for d in rows if d.superseded],
            "to_send": owed,                         # Phase 5: still owed from joining, with due dates
            "letters": [{"id": x.id, "type": x.document_type, "name": x.filename,
                         "published_at": x.published_at.isoformat() + "Z" if x.published_at else None,
                         "url": f"/api/documents/download/{quote(x.filename or '')}"} for x in letters],
            "preboarding": pre}


def queue(db: Session) -> list[EmployeeIdDocument]:
    return (db.query(EmployeeIdDocument).filter(EmployeeIdDocument.status == "pending",
                                                EmployeeIdDocument.superseded == False)  # noqa: E712
            .order_by(EmployeeIdDocument.created_at).limit(500).all())


def run_daily(db: Session, today: date | None = None) -> dict:
    """Expiry reminders: 60 and 30 days before and on the day, to the person and HR, each once."""
    from app.models.workflow import ApprovalReminder
    today = today or date.today()
    done = {(r.item_id, r.level) for r in db.query(ApprovalReminder).filter(ApprovalReminder.kind == "doc_expiry")}
    out = {"sent": 0}
    rows = (db.query(EmployeeIdDocument, Employee).join(Employee, Employee.id == EmployeeIdDocument.employee_id)
            .execution_options(skip_scope=True)
            .filter(Employee.is_active == True, EmployeeIdDocument.superseded == False,  # noqa: E712
                    EmployeeIdDocument.status != "rejected", EmployeeIdDocument.expiry_date.isnot(None),
                    EmployeeIdDocument.expiry_date <= today + timedelta(days=max(REMIND_AT))).all())
    from app.services import org_scope
    hr_of: dict = {}
    for d, e in rows:
        left = (d.expiry_date - today).days
        due = [lvl for lvl in REMIND_AT if left <= lvl and (d.id, lvl) not in done]
        if not due:
            continue
        lvl = min(due)                                 # only the nearest one (no burst of three for an old one)
        label = ID_DOCUMENT_LABELS.get(d.kind, d.kind)
        when = "today" if left == 0 else f"on {d.expiry_date:%d %b %Y}" if left > 0 else f"on {d.expiry_date:%d %b %Y} (expired)"
        _tell(db, [e.id], f"Your {label.lower()} expires {('today' if left == 0 else 'soon') if left >= 0 else 'has expired'}",
              f"{label} expires {when}. Renew it and add the new one in My documents.", "/my-documents")
        if e.id not in hr_of:
            hr_of[e.id] = org_scope.hr_covering(db, e)
        _tell(db, hr_of[e.id], f"{e.name}: {label} expires {when}",
              f"{e.name}{f' ({e.employee_code})' if e.employee_code else ''}: {label} expires {when}.", f"/employees/{e.id}")
        _whatsapp(db, e, f"your {label.lower()} expires {when}. Please renew it and add the new one in the app.")
        for x in [x for x in REMIND_AT if x >= lvl]:   # the earlier steps are covered by this one
            if (d.id, x) not in done:
                db.add(ApprovalReminder(kind="doc_expiry", item_id=d.id, level=x, sent_at=datetime.utcnow()))
                done.add((d.id, x))
        out["sent"] += 1
    out["reviews"] = _review_reminders(db, today, hr_of)
    db.commit()
    return out


def _review_reminders(db: Session, today: date, hr_of: dict) -> int:
    """§77: HR re-checks a document by its review date: told 30 days before and on the day, each once."""
    from app.models.workflow import ApprovalReminder
    from app.services import org_scope
    done = {(r.item_id, r.level) for r in db.query(ApprovalReminder).filter(ApprovalReminder.kind == "doc_review")}
    rows = (db.query(EmployeeIdDocument, Employee).join(Employee, Employee.id == EmployeeIdDocument.employee_id)
            .execution_options(skip_scope=True)
            .filter(Employee.is_active == True, EmployeeIdDocument.superseded == False,  # noqa: E712
                    EmployeeIdDocument.status != "rejected", EmployeeIdDocument.review_date.isnot(None),
                    EmployeeIdDocument.review_date <= today + timedelta(days=max(REVIEW_AT))).all())
    sent = 0
    for d, e in rows:
        left = (d.review_date - today).days
        due = [lvl for lvl in REVIEW_AT if left <= lvl and (d.id, lvl) not in done]
        if not due:
            continue
        lvl = min(due)
        label = ID_DOCUMENT_LABELS.get(d.kind, d.kind)
        when = "today" if left == 0 else f"by {d.review_date:%d %b %Y}" + (" (overdue)" if left < 0 else "")
        if e.id not in hr_of:
            hr_of[e.id] = org_scope.hr_covering(db, e)
        _tell(db, hr_of[e.id], f"{e.name}: review the {label.lower()} {when}",
              f"{e.name}{f' ({e.employee_code})' if e.employee_code else ''}: {label} is due for its review {when}.",
              f"/employees/{e.id}")
        for x in [x for x in REVIEW_AT if x >= lvl]:
            if (d.id, x) not in done:
                db.add(ApprovalReminder(kind="doc_review", item_id=d.id, level=x, sent_at=datetime.utcnow()))
                done.add((d.id, x))
        sent += 1
    return sent


# ─────────────────────────────────────────────────────────────── policies

def _audience_ok(db: Session, p: HRPolicy, e: Employee) -> bool:
    a = p.audience or {}
    # 35 B: a security policy for the people with HR access only
    if a.get("access_only") and e.role != "admin":
        return False
    ents, locs, deps = a.get("entities") or [], a.get("locations") or [], a.get("departments") or []
    if not (ents or locs or deps):
        return True
    if locs and e.location_id in locs:
        return True
    if deps and e.department_id in deps:
        return True
    if ents:
        from app.services import org_scope
        ent = org_scope.entity_of(db, e)
        if ent is not None and ent.id in ents:
            return True
    return False


def audience(db: Session, p: HRPolicy) -> list[Employee]:
    return [e for e in db.query(Employee).filter(Employee.is_active == True) if _audience_ok(db, p, e)]  # noqa: E712


def publish(db: Session, user: Employee, p: HRPolicy, require_ack: bool, aud: dict | None) -> HRPolicy:
    if not p.is_active:
        raise HTTPException(409, "Make the policy active before publishing it")
    clean = {}
    for k in ("entities", "locations", "departments"):
        ids = [int(i) for i in ((aud or {}).get(k) or [])]
        if ids:
            clean[k] = sorted(set(ids))
    if (aud or {}).get("access_only"):
        clean["access_only"] = True
    p.audience = clean or None
    p.require_ack = bool(require_ack)
    p.version = (p.version or 0) + 1
    p.published_at, p.published_by = datetime.utcnow(), user.id
    db.commit()
    if p.require_ack:
        people = [e.id for e in audience(db, p) if e.id != user.id]
        _tell(db, people, "A policy to read", f"{p.policy_name} (version {p.version}): read it and tap \"I accept\".",
              f"/policies/{p.id}", user.id)
    return p


def republish(db: Session, user: Employee, p: HRPolicy) -> HRPolicy:
    """The text of a published policy changed: the next version, to the same people, read again if needed."""
    return publish(db, user, p, bool(p.require_ack), p.audience)


def _resign_cut(p: HRPolicy) -> datetime | None:
    # 35 B: an acceptance older than resign_months must be given again
    return datetime.utcnow() - timedelta(days=round(30.44 * p.resign_months)) if p.resign_months else None


def _fresh(p: HRPolicy, a: PolicyAck | None) -> bool:
    cut = _resign_cut(p)
    return a is not None and (cut is None or a.acknowledged_at >= cut)


def acked(db: Session, p: HRPolicy, employee_id: int) -> PolicyAck | None:
    a = db.query(PolicyAck).filter(PolicyAck.policy_id == p.id, PolicyAck.version == p.version,
                                   PolicyAck.employee_id == employee_id).first()
    return a if _fresh(p, a) else None


def acknowledge(db: Session, user: Employee, p: HRPolicy, ip: str | None, device: str | None) -> PolicyAck:
    if not p.published_at or not p.require_ack or not p.is_active:
        raise HTTPException(409, "This policy doesn't need an acknowledgement")
    if not _audience_ok(db, p, user):
        raise HTTPException(404, "Policy not found")
    a = acked(db, p, user.id)
    if a:
        return a
    old = db.query(PolicyAck).filter(PolicyAck.policy_id == p.id, PolicyAck.version == p.version,
                                     PolicyAck.employee_id == user.id).first()
    if old is not None:
        # signed again after resign_months (the audit log keeps the earlier one)
        old.acknowledged_at, old.ip, old.device = datetime.utcnow(), (ip or "")[:64] or None, (device or "")[:200] or None
        db.commit()
        return old
    a = PolicyAck(policy_id=p.id, version=p.version, employee_id=user.id, ip=(ip or "")[:64] or None,
                  device=(device or "")[:200] or None)
    db.add(a)
    db.commit()
    return a


def pending_for(db: Session, user: Employee) -> list[HRPolicy]:
    rows = db.query(HRPolicy).filter(HRPolicy.is_active == True, HRPolicy.require_ack == True,  # noqa: E712
                                     HRPolicy.published_at.isnot(None)).all()
    done = {(a.policy_id, a.version): a for a in db.query(PolicyAck).filter(PolicyAck.employee_id == user.id)}
    return [p for p in rows if not _fresh(p, done.get((p.id, p.version))) and _audience_ok(db, p, user)]


def status(db: Session, p: HRPolicy) -> dict:
    people = audience(db, p)
    ack = {a.employee_id: a for a in db.query(PolicyAck).filter(PolicyAck.policy_id == p.id, PolicyAck.version == p.version)
           if _fresh(p, a)}
    done = [e for e in people if e.id in ack]
    left = [e for e in people if e.id not in ack]
    return {"policy_id": p.id, "version": p.version, "audience": len(people), "acknowledged": len(done),
            "percent": round(100 * len(done) / len(people)) if people else 0,
            "pending": [{"id": e.id, "name": e.name, "employee_code": e.employee_code, "department": e.department}
                        for e in sorted(left, key=lambda x: x.name)][:1000],
            "done": [{"id": e.id, "name": e.name, "at": ack[e.id].acknowledged_at.isoformat() + "Z"}
                     for e in sorted(done, key=lambda x: x.name)][:1000],
            "last_reminded_at": p.last_reminded_at.isoformat() + "Z" if p.last_reminded_at else None}


def remind(db: Session, user: Employee, p: HRPolicy) -> int:
    if not p.published_at or not p.require_ack:
        raise HTTPException(409, "This policy doesn't need an acknowledgement")
    if p.last_reminded_at and p.last_reminded_at > datetime.utcnow() - timedelta(hours=24):
        raise HTTPException(409, "A reminder went out in the last 24 hours: try again tomorrow")
    left = [e for e in audience(db, p) if acked(db, p, e.id) is None and e.id != user.id]
    _tell(db, [e.id for e in left], "Reminder: a policy to read", f"{p.policy_name}: please read it and tap \"I accept\".",
          f"/policies/{p.id}", user.id)
    for e in left:
        _whatsapp(db, e, f"please read the company policy \"{p.policy_name}\" in the app and accept it.")
    p.last_reminded_at = datetime.utcnow()
    db.commit()
    return len(left)


def policy_view(db: Session, p: HRPolicy, user: Employee, full: bool = True) -> dict:
    a = acked(db, p, user.id) if p.published_at else None
    out = {"id": p.id, "policy_name": p.policy_name, "category": p.category, "version": p.version,
           "require_ack": p.require_ack, "resign_months": p.resign_months, "published_at": p.published_at.isoformat() + "Z" if p.published_at else None,
           "effective_date": p.effective_date.isoformat() if p.effective_date else None,
           "acknowledged_at": a.acknowledged_at.isoformat() + "Z" if a else None,
           "needs_ack": bool(p.require_ack and p.published_at and a is None and _audience_ok(db, p, user)),
           "file": {"name": p.file_name, "url": f"/api/vault/policies/{p.id}/file"} if p.file_stored else None}
    if full:
        out["description"] = p.description
        if user.role == "admin":
            out["audience"] = p.audience or {}
    return out


# ─────────────────────────────────────────────────────────────── inbox

def inbox_items(db: Session, user: Employee) -> list[dict]:
    from app.services.inbox import _iso
    out = [{"kind": "policy", "id": p.id, "title": f"Policy to read: {p.policy_name}", "subtitle": f"Version {p.version}",
            "employee": None, "created_at": _iso(p.published_at), "overdue": False, "link": f"/policies/{p.id}",
            "actions": []} for p in pending_for(db, user)]
    if user.role == "admin":
        for d in queue(db):
            if d.employee_id == user.id:
                continue
            e = db.get(Employee, d.employee_id)
            out.append({"kind": "document", "id": d.id, "title": f"Document to check: {e.name if e else ''}",
                        "subtitle": ID_DOCUMENT_LABELS.get(d.kind, d.kind)
                                    + (f" · expires {d.expiry_date:%d %b %Y}" if d.expiry_date else ""),
                        "employee": {"id": e.id, "name": e.name, "employee_code": e.employee_code} if e else None,
                        "created_at": _iso(d.created_at), "overdue": False, "link": "/documents/check",
                        "actions": [{"action": "approve", "method": "POST", "path": f"/api/vault/documents/{d.id}/verify",
                                     "needs_note": False, "label": "Verify"},
                                    {"action": "reject", "method": "POST", "path": f"/api/vault/documents/{d.id}/reject",
                                     "needs_note": True, "note_required": True, "label": "Reject"}]})
    return out


def resign_due(db: Session) -> int:
    """35 B, daily: tell people whose acceptance of a policy ran out in the last day (sign again every N months)."""
    told = 0
    for p in db.query(HRPolicy).filter(HRPolicy.is_active == True, HRPolicy.require_ack == True,  # noqa: E712
                                       HRPolicy.published_at.isnot(None), HRPolicy.resign_months.isnot(None)):
        cut = _resign_cut(p)
        rows = db.query(PolicyAck).filter(PolicyAck.policy_id == p.id, PolicyAck.version == p.version,
                                          PolicyAck.acknowledged_at < cut,
                                          PolicyAck.acknowledged_at >= cut - timedelta(days=1)).all()
        ids = [a.employee_id for a in rows]
        if ids:
            _tell(db, ids, "Sign a policy again", f"{p.policy_name}: it is signed again every {p.resign_months} "
                  "months. Please read it and tap \"I accept\".", f"/policies/{p.id}", None)
            told += len(ids)
    return told
