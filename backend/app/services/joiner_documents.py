"""
Phase 5 (ONB-02, acceptance 1 and 2): the documents a joiner owes, each with its due date.

  clean_items / items_for   the onboarding template's document set that fits the joiner; none: the country list
  rows / build / refit      the rows at the first pre-boarding link; again when the joining day or the set changes
  required_by_joining       the required keys due by Day 1 (what pre-boarding's Documents part waits for)
  overdue / waive           past the due date and not in; HR waives one with a reason
  on_upload / on_removed / on_section / on_vault_upload / on_vault_check
                            a row follows its file: pre-boarding before Day 1, the vault after it
  at_hire                   open rows go to the employee (My Documents, Documents to Send)
  run_daily                 reminders to the joiner and HR (every 3 days at most); a ready joiner goes back
  view                      for HR, the join link and My Documents
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.candidate import Candidate
from app.models.employee import Employee
from app.models.preboarding import DOC_KINDS, CandidateFile, JoinerDocument

OPEN = ("missing", "returned")
DONE = ("verified", "waived")
REMIND_EVERY = timedelta(days=3)
KEY = re.compile(r"^[a-z][a-z0-9_]{1,19}$")
LABELS = {"photo": "Photo", "pan_card": "PAN card", "aadhaar_masked": "Aadhaar card", "passport": "Passport",
          "visa": "Visa", "national_id": "National ID", "education": "Education certificate",
          "relieving": "Relieving letter", "bank_proof": "Bank passbook or cancelled cheque", "other": "Other document"}
VAULT_KIND = {"pan_card": "national_id", "aadhaar_masked": "national_id", "passport": "passport", "visa": "visa",
              "national_id": "national_id", "education": "degree"}


def _err(loc: list, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"}])


# ─────────────────────────────────────────────────────────────── the set

def clean_items(items) -> list[dict]:
    """A template's document set, checked: key (20 characters), label, required, due days (-60 to 365), restricted,
    the vault kind used after Day 1, a form template to fill and sign."""
    from app.models.org import ID_DOCUMENT_KINDS
    out, seen = [], set()
    for n, i in enumerate(items or []):
        if not isinstance(i, dict):
            raise _err(["documents", n], "A document")
        key = str(i.get("key") or "").strip().lower()
        if not KEY.match(key):
            raise _err(["documents", n, "key"], "A short key: letters, digits and _ (2 to 20)")
        if key in seen:
            raise _err(["documents", n, "key"], "Listed twice")
        seen.add(key)
        label = str(i.get("label") or LABELS.get(key) or "").strip()
        if not 2 <= len(label) <= 120:
            raise _err(["documents", n, "label"], "A name for the document (2 to 120 characters)")
        try:
            due = int(i.get("due_days") or 0)
        except (TypeError, ValueError):
            raise _err(["documents", n, "due_days"], "Days from the joining day") from None
        if not -60 <= due <= 365:
            raise _err(["documents", n, "due_days"], "From 60 days before to 365 days after joining")
        vault_kind = i.get("vault_kind") or VAULT_KIND.get(key) or "other"
        if vault_kind not in ID_DOCUMENT_KINDS:
            raise _err(["documents", n, "vault_kind"], "A kind of document in the vault")
        form = i.get("form_template_id")
        try:
            grades = sorted({int(g) for g in (i.get("grade_ids") or [])})
        except (TypeError, ValueError):
            raise _err(["documents", n, "grade_ids"], "Pick grades from the list") from None
        out.append({"key": key, "label": label, "required": bool(i.get("required", True)), "due_days": due,
                    "restricted": bool(i.get("restricted")), "vault_kind": vault_kind,
                    "form_template_id": int(form) if form else None, **({"grade_ids": grades} if grades else {})})
    if len(out) > 40:
        raise _err(["documents"], "At most 40 documents")
    return out


def check_forms(db: Session, items: list[dict]) -> None:
    """A form in the set is sent with no one to type into it: every field comes from the record or the joiner,
    and the joiner is its only signer."""
    from app.models.esign import SignTemplate
    from app.services import esign
    for n, i in enumerate(items):
        if not i.get("form_template_id"):
            continue
        t = db.get(SignTemplate, i["form_template_id"])
        if t is None or not t.is_active:
            raise _err(["documents", n, "form_template_id"], "Choose an active e-sign template")
        asked = {f["key"] for f in t.signer_fields or []}
        typed = [k for k in esign.typed_fields(t.html) if k not in asked]
        if typed:
            raise _err(["documents", n, "form_template_id"],
                       f"HR types {', '.join(typed)} for each request: make them fields the signer fills")
        if any(p != 1 for p in esign.spots_in(t.html)):
            raise _err(["documents", n, "form_template_id"], "The joiner is the only signer: one signature spot")


def items_for(db: Session, c: Candidate) -> list[dict]:
    """The set of the onboarding template that fits this joiner; a template with none: the country list."""
    from app.services import journeys, preboarding
    tpl = journeys.pick_template(db, "onboarding", c)
    try:
        items = clean_items(tpl.documents) if tpl is not None else []
    except HTTPException:
        items = []                                         # a bad saved set never stops a joiner
    if items:                                              # an item for some grades only: the joiner's grade decides
        return [i for i in items if not i.get("grade_ids") or c.grade_id in i["grade_ids"]]
    return [{"key": k, "label": LABELS.get(k, k), "required": True, "due_days": 0, "restricted": False,
             "vault_kind": VAULT_KIND.get(k, "other"), "form_template_id": None} for k in preboarding.country_list(db, c)]


# ─────────────────────────────────────────────────────────────── the rows

def _q(db: Session, c: Candidate):
    return (db.query(JoinerDocument).execution_options(skip_scope=True)
            .filter(JoinerDocument.candidate_id == c.id).order_by(JoinerDocument.due_date, JoinerDocument.id))


def rows(db: Session, c: Candidate) -> list[JoinerDocument]:
    """The joiner's rows; made on first sight for a joiner already in pre-boarding before this existed."""
    out = _q(db, c).all()
    if not out and c.status in ("accepted", "preboarding", "ready"):
        build(db, c)
        out = _q(db, c).all()
    return out


def _file_of(db: Session, c: Candidate, key: str) -> CandidateFile | None:
    return (db.query(CandidateFile).filter(CandidateFile.candidate_id == c.id, CandidateFile.kind == key)
            .order_by(CandidateFile.id.desc()).first())


def build(db: Session, c: Candidate) -> int:
    """The rows from the set (none yet). A file sent before keeps its row uploaded, or verified with the section."""
    from app.services import preboarding
    if _q(db, c).first() is not None:
        return 0
    pb = preboarding.get(db, c, create=False)
    checked = pb is not None and preboarding._state(pb, "documents")["status"] == "verified"
    n = 0
    for i in items_for(db, c):
        r = JoinerDocument(candidate_id=c.id, key=i["key"], label=i["label"], required=i["required"],
                           due_date=c.joining_date + timedelta(days=i["due_days"]), restricted=i["restricted"],
                           vault_kind=i["vault_kind"], status="missing")
        f = _file_of(db, c, i["key"])
        if f is not None:
            r.status, r.candidate_file_id = ("verified" if checked else "uploaded"), f.id
            f.restricted = f.restricted or r.restricted
        db.add(r)
        n += 1
        if i["form_template_id"]:
            db.flush()
            from app.services import signer_forms
            signer_forms.ask(db, c, r, i["form_template_id"])
    db.flush()
    return n


def refit(db: Session, c: Candidate) -> None:
    """After the joining day or the set changed: due dates move, new items come, items never sent go."""
    have = {r.key: r for r in _q(db, c)}
    if not have:
        return
    want = {i["key"]: i for i in items_for(db, c)}
    for key, r in have.items():
        i = want.get(key)
        if i is None:
            if r.status == "missing" and not r.sign_request_id:
                db.delete(r)
            continue
        r.due_date, r.required, r.label = c.joining_date + timedelta(days=i["due_days"]), i["required"], i["label"]
        r.restricted, r.vault_kind = i["restricted"], i["vault_kind"]
        if r.sign_request_id:
            from app.services import signer_forms
            signer_forms.extend(db, c, r)
    for key, i in want.items():
        if key not in have:
            db.add(JoinerDocument(candidate_id=c.id, key=key, label=i["label"], required=i["required"],
                                  due_date=c.joining_date + timedelta(days=i["due_days"]),
                                  restricted=i["restricted"], vault_kind=i["vault_kind"], status="missing"))
    db.flush()


def keys(db: Session, c: Candidate) -> set[str]:
    return {r.key for r in _q(db, c)}


def required_by_joining(db: Session, c: Candidate) -> list[str] | None:
    """The required keys due by Day 1 and not waived; None when the joiner has no rows yet."""
    rs = _q(db, c).all()
    if not rs:
        return None
    return [r.key for r in rs if r.required and r.status != "waived" and r.due_date <= c.joining_date
            and not r.sign_request_id]


def overdue(r: JoinerDocument, today: date | None = None) -> bool:
    return r.status not in DONE and r.status != "uploaded" and r.due_date < (today or date.today())


def blocking(db: Session, c: Candidate, today: date | None = None) -> list[JoinerDocument]:
    """Required documents past their due date, neither in nor waived: they stop Ready to Join."""
    return [r for r in _q(db, c) if r.required and overdue(r, today)]


def unsigned_forms(db: Session, c: Candidate) -> list[JoinerDocument]:
    """Required forms due by Day 1 the joiner has not signed yet (a signed form counts as done)."""
    return [r for r in _q(db, c) if r.sign_request_id and r.required and r.status not in DONE
            and r.due_date <= c.joining_date]


def waive(db: Session, hr: Employee, c: Candidate, key: str, reason: str, request=None) -> JoinerDocument:
    from app.services import preboarding
    from app.services.audit_service import log_action
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise _err(["reason"], "Say why it is not needed")
    r = _q(db, c).filter(JoinerDocument.key == key).first()
    if r is None:
        raise HTTPException(404, "Document not found")
    if r.status in DONE:
        raise HTTPException(409, f"This document is already {r.status}")
    r.status, r.waive_reason, r.waived_by, r.waived_at = "waived", reason[:300], hr.id, datetime.utcnow()
    db.flush()
    pb = preboarding.get(db, c, create=False)
    if pb is not None and c.status != "hired":
        preboarding.upload_state(db, c, pb)
    db.commit()
    if c.status != "hired":
        preboarding.check_ready(db, c)
    log_action(db, "joiner_document_waived", hr.id, {"candidate_id": c.id, "key": key, "reason": reason[:300]},
               request=request, resource_type="candidate", resource_id=c.id)
    return r


# ─────────────────────────────────────────────────────────────── following the files

def _row(db: Session, c: Candidate, key: str) -> JoinerDocument | None:
    return _q(db, c).filter(JoinerDocument.key == key).first()


def on_upload(db: Session, c: Candidate, f: CandidateFile) -> None:
    r = _row(db, c, f.kind)
    if r is None:
        return
    r.candidate_file_id = f.id
    if r.status in OPEN:
        r.status, r.note = "uploaded", None
    f.restricted = r.restricted


def on_removed(db: Session, c: Candidate, kind: str) -> None:
    r = _row(db, c, kind)
    if r is not None and r.status == "uploaded":
        r.status, r.candidate_file_id = "missing", None


def on_section(db: Session, c: Candidate, verified: bool, note: str | None = None) -> None:
    """HR checked (or sent back) pre-boarding's Documents part: its uploaded rows follow."""
    for r in _q(db, c).filter(JoinerDocument.status == "uploaded", JoinerDocument.candidate_file_id.isnot(None)):
        r.status, r.note = ("verified", None) if verified else ("returned", (note or "")[:300] or None)


def open_for_employee(db: Session, emp: Employee) -> list[JoinerDocument]:
    return (db.query(JoinerDocument).filter(JoinerDocument.employee_id == emp.id,
                                            JoinerDocument.status.notin_(DONE))
            .order_by(JoinerDocument.due_date).all())


def owed_row(db: Session, emp: Employee, key: str) -> JoinerDocument:
    """A document this employee still owes from joining (checked before their upload is stored)."""
    r = db.query(JoinerDocument).filter(JoinerDocument.employee_id == emp.id, JoinerDocument.key == key).first()
    if r is None or r.status in DONE or r.sign_request_id:
        raise _err(["item_key"], "Not a document you still owe")
    return r


def on_vault_upload(db: Session, r: JoinerDocument, doc) -> None:
    """Sent after Day 1 (My Documents): the vault document is linked to the row, restricted as the row is."""
    r.vault_document_id, r.status, r.note = doc.id, "uploaded", None
    doc.restricted = doc.restricted or r.restricted


def on_vault_check(db: Session, doc) -> None:
    r = db.query(JoinerDocument).filter(JoinerDocument.vault_document_id == doc.id).first()
    if r is None:
        return
    if doc.status == "verified":
        r.status, r.note = "verified", None
    elif doc.status == "rejected":
        r.status, r.note = "returned", (doc.reject_reason or "")[:300] or None


def at_hire(db: Session, c: Candidate, emp: Employee) -> None:
    for r in _q(db, c):
        r.employee_id = emp.id


# ─────────────────────────────────────────────────────────────── the daily job

def _text(lang: str | None, label: str, due: date) -> tuple[str, str]:
    from app.services import messaging
    t = messaging.IN_APP.get(lang or "", {}).get("doc_overdue")
    params = {"doc": label, "date": f"{due:%d %b %Y}"}
    title, text = t if t else ("A document is overdue", "{doc} was due on {date}. Please send it in My Documents.")
    for k, v in params.items():
        title, text = title.replace("{" + k + "}", v), text.replace("{" + k + "}", v)
    return title, messaging.local_months(text, lang) if t else text


def run_daily(db: Session, today: date | None = None) -> dict:
    from app.services import candidates, messaging, org_scope, preboarding
    from app.services.notification_service import notify
    today = today or date.today()
    now = datetime.utcnow()
    out = {"reminders": 0, "back_from_ready": 0}
    due = (db.query(JoinerDocument).execution_options(skip_scope=True)
           .filter(JoinerDocument.status.in_(OPEN), JoinerDocument.due_date < today)
           .order_by(JoinerDocument.candidate_id, JoinerDocument.due_date).all())
    by_joiner: dict[int, list[JoinerDocument]] = {}
    for r in due:
        if r.reminded_at is None or r.reminded_at <= now - REMIND_EVERY:
            by_joiner.setdefault(r.candidate_id, []).append(r)
    for cid, rs in by_joiner.items():
        c = db.query(Candidate).execution_options(skip_scope=True).filter(Candidate.id == cid).first()
        if c is None or c.status in ("dropped", "declined", "expired"):
            continue
        try:
            emp = (db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == c.employee_id).first()
                   if c.employee_id else None)
            labels = ", ".join(r.label for r in rs)
            if emp is not None:
                for r in rs:
                    title, text = _text(None, r.label, r.due_date)
                    notify(db, emp.id, title=title, message=text, category="document", link="/my-documents",
                           event="doc_overdue", params={"doc": r.label, "date": f"{r.due_date:%d %b %Y}"},
                           commit=False)
                hr_ids, link = org_scope.hr_covering(db, emp), f"/employees/{emp.id}"
            else:
                ent = candidates.entity_of(db, c)
                for r in rs:
                    _, text = _text(c.language, r.label, r.due_date)
                    messaging.notify_phone(db, c.phone, ent.country if ent else None, "hr_message", lang=c.language,
                                           candidate_id=c.id, name=c.name.split(" ")[0], message=text)
                from types import SimpleNamespace
                hr_ids = org_scope.hr_covering(db, SimpleNamespace(id=0, location=c.location, division_id=None))
                link = f"/joiners/{c.id}"
            for hid in hr_ids:
                notify(db, hid, title="Joiner documents overdue", message=f"{c.name}: {labels}", category="task",
                       link=link, commit=False)
            for r in rs:
                r.reminded_at = now
            out["reminders"] += len(rs)
            db.commit()
        except Exception:  # noqa: BLE001  (one joiner never stops the rest)
            db.rollback()
    for c in db.query(Candidate).execution_options(skip_scope=True).filter(Candidate.status == "ready"):
        if blocking(db, c, today) and not preboarding.check_ready(db, c):
            out["back_from_ready"] += 1
    return out


# ─────────────────────────────────────────────────────────────── views

def view(r: JoinerDocument, viewer: Employee | None = None, public: bool = False, today: date | None = None) -> dict:
    from app.services import vault
    hidden = viewer is not None and vault.blocked(viewer, r) and r.employee_id != viewer.id
    out = {"key": r.key, "label": r.label, "required": r.required, "due_date": r.due_date.isoformat(),
           "status": r.status, "overdue": overdue(r, today), "after_joining": r.due_date > r.candidate.joining_date
           if r.candidate is not None else False, "note": r.note, "vault_kind": r.vault_kind,
           "form": bool(r.sign_request_id)}
    if not public:
        out.update(restricted=r.restricted, hidden=hidden, waive_reason=r.waive_reason,
                   waived_at=r.waived_at.isoformat() + "Z" if r.waived_at else None,
                   candidate_file_id=None if hidden else r.candidate_file_id,
                   vault_document_id=None if hidden else r.vault_document_id,
                   sign_request_id=r.sign_request_id)
    return out
