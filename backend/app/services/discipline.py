"""Roadmap 43 B: disciplinary cases (employment relations).

Who sees a case: its handlers (HR with Employment Relations whose companies cover the person), the inquiry officer
and the appeal authority; each of their views is audited. The one who raised it (a manager, or the grievance
committee) sees the status only. The person sees their letters, replies, hearings, outcome and appeal (My Cases).
§78 C: a restricted case's handlers are only the HR named on it (services/case_access.py).

Steps: review -> show-cause (a letter, a reply date) -> the reply -> accept / a minor penalty / an inquiry
(officer, hearings, minutes, findings) -> a penalty (letter, appeal window) -> an appeal -> closed.
Penalties per country are data (PENALTY_LISTS). A fine reaches payroll once an HR Head approves it; a suspension
during an inquiry blocks punches and gate passes, and in India its subsistence allowance reaches payroll (paid
days added back) once an HR Head approves the suspension.

    create / review / show_cause / reply / statement / decide / hearing / minutes / findings / note
    suspend / approve_suspension / end_suspension / delay / give_penalty / decide_penalty / appeal
    decide_appeal / close / acknowledge
    suspended_on(db, employee_id, day)     punches and gate passes refuse a suspended person
    increment_stopped(db, today)           people a pay revision leaves out
    daily(db)                              alerts, subsistence lines, closing when the appeal window ends
"""
from __future__ import annotations

import calendar
import json
import os
import secrets
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.app_setting import AppSetting
from app.models.discipline import (CATEGORIES, OUTCOMES, PENALTY_KINDS, STAGES, WARNINGS, DisciplineCase,
                                   DisciplineEvent, DisciplinePenalty)
from app.models.employee import Employee
from app.services import discipline_letters as letters
from app.services.audit_service import log_action

SETTINGS_KEY = "discipline"
DEFAULTS = {"reply_days": 7, "appeal_days": 7, "warning_months": 12, "fine_days": 5,
            "suspension_days": {"IN": 4, "AE": 14}, "sa_first_days": 90, "sa_first_pct": 50, "sa_after_pct": 75,
            "suspension_alert_days": 80}
# what each country allows (the rest use India's list, without a fine)
PENALTY_LISTS = {"IN": ("oral_warning", "written_warning", "final_warning", "suspension", "stop_increment",
                        "stop_promotion", "termination"),
                 "AE": ("written_warning", "final_warning", "fine", "suspension", "stop_increment",
                        "stop_promotion", "termination")}
MINOR = WARNINGS + ("fine",)                  # may be given without an inquiry
OPEN = tuple(k for k in STAGES if k != "closed")
SHARED = {"show_cause", "reply", "statement", "inquiry", "hearing", "minutes", "findings", "suspension",
          "suspension_end", "penalty", "appeal", "appeal_outcome", "closed", "counselled"}
STAFF = ("handler", "officer", "authority")
EVENT_LABELS = {"raised": "Raised", "counselled": "Counselled", "show_cause": "Show-Cause Notice",
                "reply": "Reply", "statement": "Statement Recorded", "inquiry": "Inquiry Ordered",
                "hearing": "Hearing", "minutes": "Minutes", "findings": "Findings", "suspension": "Suspended",
                "suspension_approved": "Subsistence Allowance Approved", "suspension_end": "Suspension Ended",
                "delay": "Delay by the Person", "penalty": "Penalty", "penalty_approved": "Fine Approved",
                "penalty_refused": "Fine Refused", "appeal": "Appeal", "appeal_outcome": "Decision on the Appeal",
                "closed": "Closed", "note": "Note", "evidence": "Evidence Added"}
FILES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents",
                         "discipline")
MAX_FILE, MAX_FILES = 8 * 1024 * 1024, 5
_TYPES = {"application/pdf": (b"%PDF",), "image/jpeg": (b"\xff\xd8",), "image/png": (b"\x89PNG",),
          "image/webp": (b"RIFF",)}
_EXT = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _text(data: dict, key: str, low: int = 0, high: int = 5000, label: str = "Write it") -> str | None:
    v = str(data.get(key) or "").strip()
    if len(v) < low:
        raise _err(key, label)
    if len(v) > high:
        raise _err(key, f"At most {high} characters")
    return v or None


def _date(data: dict, key: str, required: bool = True) -> date | None:
    v = data.get(key)
    if v in (None, ""):
        if required:
            raise _err(key, "A date")
        return None
    if isinstance(v, date) and not isinstance(v, datetime):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise _err(key, "A date, YYYY-MM-DD") from None


def _when(data: dict, key: str) -> datetime:
    v = data.get(key)
    if isinstance(v, datetime):
        return v.replace(tzinfo=None)
    try:
        return datetime.fromisoformat(str(v or "").replace("Z", ""))
    except ValueError:
        raise _err(key, "A date and time") from None


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


# ─────────────────────────────────────────────────────────────── settings and rules

def settings(db: Session) -> dict:
    row = db.get(AppSetting, SETTINGS_KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    out = {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}
    out["suspension_days"] = {**DEFAULTS["suspension_days"], **(saved.get("suspension_days") or {})}
    return out


def save_settings(db: Session, hr: Employee, data: dict, request=None) -> dict:
    cur = settings(db)
    bounds = {"reply_days": (1, 30), "appeal_days": (1, 60), "warning_months": (1, 60), "fine_days": (1, 30),
              "sa_first_days": (1, 365), "sa_first_pct": (0, 100), "sa_after_pct": (0, 100),
              "suspension_alert_days": (1, 365)}
    for k, (lo, hi) in bounds.items():
        if k in data and data[k] not in (None, ""):
            try:
                v = int(data[k])
            except (TypeError, ValueError):
                raise _err(k, "A whole number") from None
            if not lo <= v <= hi:
                raise _err(k, f"From {lo} to {hi}")
            cur[k] = v
    for c, v in (data.get("suspension_days") or {}).items():
        try:
            v = int(v)
        except (TypeError, ValueError):
            raise _err("suspension_days", "Whole days") from None
        if len(str(c)) != 2 or not 1 <= v <= 90:
            raise _err("suspension_days", "A country code and 1 to 90 days")
        cur["suspension_days"][str(c).upper()] = v
    row = db.get(AppSetting, SETTINGS_KEY)
    if row is None:
        db.add(AppSetting(key=SETTINGS_KEY, value=json.dumps(cur)))
    else:
        row.value = json.dumps(cur)
    db.commit()
    log_action(db, "discipline_settings_changed", hr.id, cur, request=request, resource_type="settings")
    return cur


def country_of(db: Session, emp: Employee) -> str:
    from app.services import org_scope
    ent = org_scope.entity_of(db, emp)
    return ((ent.country if ent else None) or "IN").upper()


def penalty_kinds(country: str) -> tuple:
    return PENALTY_LISTS.get(country, PENALTY_LISTS["IN"])


def _day_pay(emp: Employee) -> float:
    if (emp.pay_basis or "monthly") == "daily" and emp.pay_rate:
        return float(emp.pay_rate)
    return float(emp.monthly_salary or 0) / 30


# ─────────────────────────────────────────────────────────────── who sees what

def handler_ids(db: Session, emp: Employee) -> set[int]:
    from app.services import org_scope
    return set(org_scope.hr_covering(db, emp, "relations"))


def is_handler(db: Session, user: Employee, emp: Employee) -> bool:
    return user.role == "admin" and user.id != emp.id and user.id in handler_ids(db, emp)


def case_handlers(db: Session, case: DisciplineCase, emp: Employee | None = None) -> set[int]:
    """The case's handlers; §78 C: a restricted case's are only the HR named on it."""
    from app.services import case_access
    emp = emp if emp is not None else db.get(Employee, case.employee_id)
    return case_access.allowed(db, "discipline", case.id, handler_ids(db, emp)) if emp is not None else set()


def role_of(db: Session, user: Employee, case: DisciplineCase) -> str | None:
    from app.services import case_access
    if user.id == case.employee_id:
        return "subject"
    emp = db.get(Employee, case.employee_id)
    if emp is not None and is_handler(db, user, emp) and case_access.may_see(db, "discipline", case.id, user):
        return "handler"
    if user.id == case.inquiry_officer_id and case.stage != "review":
        return "officer"
    if user.id == case.appeal_authority_id and case.stage in ("penalty", "appeal", "closed"):
        return "authority"
    if user.id == case.raised_by_id:
        return "raiser"
    return None


def get_case(db: Session, user: Employee, case_id: int, request=None, roles=STAFF) -> tuple[DisciplineCase, str]:
    case = db.query(DisciplineCase).execution_options(skip_scope=True).filter(DisciplineCase.id == case_id).first()
    role = role_of(db, user, case) if case is not None else None
    if role not in roles:
        raise HTTPException(404, "Case not found")
    if role in STAFF and request is not None:
        log_action(db, "discipline_case_viewed", user.id, {"case": case.number}, request=request,
                   resource_type="discipline_case", resource_id=case.id)
    return case, role


def _hr_head(db: Session, hr: Employee, case: DisciplineCase, proposer_id: int | None) -> None:
    """An HR Head (full HR, a handler) approves pay effects; another one than who proposed it, when there is one."""
    from app.core.permissions import hr_role_of
    emp = db.get(Employee, case.employee_id)
    hs = case_handlers(db, case, emp)                                    # §78 C: the named HR on a restricted case
    if hr_role_of(hr) != "full" or not is_handler(db, hr, emp) or hr.id not in hs:
        raise HTTPException(403, "An HR Head approves pay effects")
    if proposer_id == hr.id:
        others = [i for i in hs if i != hr.id]
        heads = [e for e in db.query(Employee).filter(Employee.id.in_(others or [-1]))
                 if hr_role_of(e) == "full"]
        if heads:
            raise HTTPException(403, "Another HR Head approves this: you proposed it")


def may_approve(db: Session, hr: Employee | None, case: DisciplineCase, proposer_id: int | None) -> bool:
    if hr is None:
        return False
    try:
        _hr_head(db, hr, case, proposer_id)
    except HTTPException:
        return False
    return True


# ─────────────────────────────────────────────────────────────── files

def _sniff(data: bytes) -> str | None:
    for ctype, magics in _TYPES.items():
        if any(data.startswith(m) for m in magics):
            return ctype
    return None


def store_files(files: list[tuple[str, bytes]], prefix: str) -> list[dict]:
    from app.services import filestore
    files = [(n, d) for n, d in files or [] if d]
    if len(files) > MAX_FILES:
        raise _err("files", f"At most {MAX_FILES} files at a time")
    out = []
    for name, data in files:
        if len(data) > MAX_FILE:
            raise HTTPException(413, f"{name}: over 8 MB. Send a smaller photo or PDF.")
        ctype = _sniff(data)
        if ctype is None:
            raise HTTPException(415, f"{name}: a photo (JPG, PNG, WebP) or a PDF, please")
        os.makedirs(FILES_DIR, exist_ok=True)
        stored = f"{prefix}-{secrets.token_hex(8)}{_EXT[ctype]}"
        filestore.write(os.path.join(FILES_DIR, stored), data)
        out.append({"stored": stored, "name": (name or stored)[:120], "type": ctype, "size": len(data)})
    return out


def file_path(stored: str) -> str:
    return os.path.join(FILES_DIR, os.path.basename(stored))


def file_of(case: DisciplineCase, role: str, where: str, index: int) -> dict:
    """A file the viewer may open: "case" (evidence; the person only what a notice shared) or an event id."""
    if where == "case":
        files = case.files or []
        if role == "subject":
            shared = {i for e in case.events if e.kind == "show_cause" for i in (e.data or {}).get("shared") or []}
            if index not in shared:
                raise HTTPException(404, "File not found")
    else:
        ev = next((e for e in case.events if str(e.id) == str(where)), None)
        if ev is None or (role == "subject" and ev.kind not in SHARED):
            raise HTTPException(404, "File not found")
        files = ev.files or []
    if not 0 <= index < len(files):
        raise HTTPException(404, "File not found")
    return files[index]


# ─────────────────────────────────────────────────────────────── views

def _name(db: Session, emp_id: int | None) -> str | None:
    e = db.get(Employee, emp_id) if emp_id else None
    return e.name if e else None


def _iso(v):
    return v.isoformat() if v else None


def _utc(v):
    return v.isoformat() + "Z" if v else None


def _next_date(case: DisciplineCase) -> tuple[str | None, str | None]:
    today = date.today()
    if case.stage == "show_cause" and case.reply_due:
        return case.reply_due.isoformat(), "Reply due"
    if case.stage == "inquiry":
        nxt = [e.hearing_at for e in case.events if e.kind == "hearing" and e.hearing_at
               and e.hearing_at.date() >= today]
        if nxt:
            return min(nxt).isoformat(), "Hearing"
    if case.stage == "penalty" and case.appeal_due:
        return case.appeal_due.isoformat(), "Appeal window ends"
    return None, None


def _penalty_view(p: DisciplinePenalty, today: date) -> dict:
    return {"id": p.id, "kind": p.kind, "label": PENALTY_KINDS.get(p.kind, p.kind), "amount": p.amount,
            "days": p.days, "year": p.year, "month": p.month, "starts_on": _iso(p.starts_on),
            "ends_on": _iso(p.ends_on), "expires_on": _iso(p.expires_on), "status": p.status, "note": p.note,
            "expired": bool(p.expires_on and p.expires_on < today), "approved_at": _utc(p.approved_at)}


def _event_view(db: Session, e: DisciplineEvent) -> dict:
    return {"id": e.id, "kind": e.kind, "label": EVENT_LABELS.get(e.kind, e.kind), "by": _name(db, e.by_id),
            "at": _utc(e.at), "text": e.text, "data": e.data or {}, "document_id": e.document_id, "lang": e.lang,
            "hearing_at": _iso(e.hearing_at), "acknowledged_at": _utc(e.acknowledged_at),
            "files": [{"name": f["name"], "type": f.get("type"), "size": f.get("size")} for f in e.files or []]}


def _doc_name(db: Session, doc_id: int | None) -> str | None:
    from app.models.document import Document
    d = db.get(Document, doc_id) if doc_id else None
    return d.filename if d else None


def summary(db: Session, case: DisciplineCase) -> dict:
    emp = db.get(Employee, case.employee_id)
    nd, nl = _next_date(case)
    return {"id": case.id, "number": case.number, "category": case.category,
            "category_label": CATEGORIES.get(case.category, case.category), "stage": case.stage,
            "stage_label": STAGES.get(case.stage, case.stage), "outcome": case.outcome,
            "outcome_label": OUTCOMES.get(case.outcome or "", None),
            "employee": {"id": emp.id, "name": emp.name, "employee_code": emp.employee_code,
                         "department": emp.department, "designation": emp.designation} if emp else None,
            "incident_date": _iso(case.incident_date), "opened": _utc(case.created_at), "closed": _utc(case.closed_at),
            "age_days": ((case.closed_at or datetime.utcnow()) - case.created_at).days, "next_date": nd,
            "next_label": nl, "suspended": bool(case.suspended_from and not case.suspended_to),
            "raised_as": case.raised_as}


def case_view(db: Session, case: DisciplineCase, role: str, viewer: Employee | None = None) -> dict:
    """Everything, for its handlers (the officer and the appeal authority see it too, without the pay)."""
    from app.models.hr_policy import HRPolicy
    today = date.today()
    pol = db.get(HRPolicy, case.policy_id) if case.policy_id else None
    out = {**summary(db, case), "role": role, "place": case.place, "description": case.description,
           "witnesses": case.witnesses or [], "files": [{"name": f["name"], "type": f.get("type"),
                                                         "size": f.get("size")} for f in case.files or []],
           "policy": {"id": pol.id, "name": pol.policy_name, "version": case.policy_version} if pol else None,
           "clause": case.clause, "country": case.country, "reply_due": _iso(case.reply_due),
           "raised_by": _name(db, case.raised_by_id), "inquiry_officer": _name(db, case.inquiry_officer_id),
           "inquiry_officer_id": case.inquiry_officer_id, "co_worker": case.co_worker,
           "appeal_authority": _name(db, case.appeal_authority_id), "appeal_due": _iso(case.appeal_due),
           "suspended_from": _iso(case.suspended_from), "suspended_to": _iso(case.suspended_to),
           "suspension_approved": bool(case.suspension_approved_by), "worker_delay_days": case.worker_delay_days,
           "events": [{**_event_view(db, e), "document": _doc_name(db, e.document_id)} for e in case.events],
           "penalties": [{**_penalty_view(p, today), "can_approve": p.status == "proposed" and role == "handler"
                          and may_approve(db, viewer, case, p.proposed_by)} for p in case.penalties],
           "penalty_kinds": [{"key": k, "label": PENALTY_KINDS[k], "minor": k in MINOR}
                             for k in penalty_kinds(case.country)],
           "history": history(db, case.employee_id, exclude=case.id, viewer=viewer),
           "can": _can(db, case, role, viewer), "restricted": role == "handler" and _restricted(db, case)}
    if case.stage in ("penalty", "appeal") or case.suspended_from:
        s = settings(db)
        out["limits"] = {"suspension_days": s["suspension_days"].get(case.country, s["suspension_days"]["IN"]),
                         "fine_cap": round(s["fine_days"] * _day_pay(db.get(Employee, case.employee_id)), 2)
                         if case.country == "AE" else None}
    return out


def _can(db: Session, case: DisciplineCase, role: str, viewer: Employee | None) -> dict:
    h, st = role == "handler", case.stage
    shown = any(e.kind == "show_cause" for e in case.events)
    findings = any(e.kind == "findings" for e in case.events)
    waiting = st == "show_cause" and not any(e.kind in ("reply", "statement") for e in case.events) \
        and bool(case.reply_due) and case.reply_due >= date.today()
    return {"review": h and st == "review", "show_cause": h and st in ("review", "show_cause", "decision"),
            "statement": h and st in ("show_cause", "decision"),
            "decide": h and st in ("show_cause", "decision") and shown and not waiting,
            "hearing": role in ("handler", "officer") and st == "inquiry",
            "findings": role in ("handler", "officer") and st == "inquiry",
            "penalty": h and ((st == "decision" and shown) or (st == "inquiry" and findings)),
            "major": h and st == "inquiry" and findings,
            "suspend": h and st in ("show_cause", "decision", "inquiry") and not case.suspended_from,
            "end_suspension": h and bool(case.suspended_from) and not case.suspended_to,
            "approve_suspension": h and bool(case.suspended_from) and not case.suspension_approved_by
                                  and case.country == "IN" and may_approve(db, viewer, case, next(
                                      (e.by_id for e in case.events if e.kind == "suspension"), None)),
            "awaiting_head": h and bool(case.suspended_from) and not case.suspension_approved_by
                             and case.country == "IN",
            "appeal_decide": role in ("handler", "authority") and st == "appeal",
            "close": h and st in OPEN and st != "appeal", "note": role in STAFF,
            "settings": h}


def _restricted(db: Session, case: DisciplineCase) -> bool:
    from app.services import case_access
    return case_access.is_restricted(db, "discipline", case.id)


def history(db: Session, employee_id: int, exclude: int | None = None, viewer: Employee | None = None) -> list[dict]:
    """The person's other cases and their penalties: a warning past its expiry is shown, not counted. §78 C: a
    restricted case only for whom it allows (or who works on it by role)."""
    from app.services import case_access
    today = date.today()
    hidden = case_access.hidden_ids(db, "discipline", viewer)
    out = []
    for c in (db.query(DisciplineCase).execution_options(skip_scope=True)
              .filter(DisciplineCase.employee_id == employee_id, DisciplineCase.id != (exclude or -1))
              .order_by(DisciplineCase.created_at.desc())):
        if c.id in hidden and (viewer is None or role_of(db, viewer, c) not in STAFF):
            continue
        out.append({"id": c.id, "number": c.number, "category_label": CATEGORIES.get(c.category, c.category),
                    "stage_label": STAGES.get(c.stage), "outcome_label": OUTCOMES.get(c.outcome or "", None),
                    "opened": _utc(c.created_at),
                    "penalties": [_penalty_view(p, today) for p in c.penalties if p.status != "cancelled"
                                  and p.kind != "subsistence"]})
    return out


def active_warnings(db: Session, employee_id: int, today: date | None = None) -> list[DisciplinePenalty]:
    today = today or date.today()
    return (db.query(DisciplinePenalty).execution_options(skip_scope=True)
            .filter(DisciplinePenalty.employee_id == employee_id, DisciplinePenalty.kind.in_(WARNINGS),
                    DisciplinePenalty.status != "cancelled",
                    or_(DisciplinePenalty.expires_on.is_(None), DisciplinePenalty.expires_on >= today)).all())


def status_view(db: Session, case: DisciplineCase) -> dict:
    """For the one who raised it: where it is, nothing more."""
    s = summary(db, case)
    return {k: s[k] for k in ("id", "number", "category_label", "stage_label", "outcome_label", "employee", "opened",
                              "closed")} | {"role": "raiser"}


def mine_view(db: Session, case: DisciplineCase) -> dict:
    """For the person: the notices and letters, their replies, the hearings, the outcome and the appeal."""
    today = date.today()
    shared = sorted({i for e in case.events if e.kind == "show_cause" for i in (e.data or {}).get("shared") or []})
    replied = any(e.kind == "reply" for e in case.events)
    appealed = any(e.kind == "appeal" for e in case.events)
    return {"id": case.id, "number": case.number, "category": case.category, "stage": case.stage,
            "outcome": case.outcome, "opened": _utc(case.created_at), "reply_due": _iso(case.reply_due),
            "appeal_due": _iso(case.appeal_due), "co_worker": case.co_worker,
            "inquiry_officer": _name(db, case.inquiry_officer_id) if case.stage != "review" else None,
            "appeal_authority": _name(db, case.appeal_authority_id),
            "suspended_from": _iso(case.suspended_from), "suspended_to": _iso(case.suspended_to),
            "events": [{**{k: v for k, v in _event_view(db, e).items() if k != "by"},
                        "by": _name(db, e.by_id) if e.kind in ("reply", "appeal") else None,
                        "document": _doc_name(db, e.document_id)}
                       for e in case.events if e.kind in SHARED],
            "evidence": [{"index": i, "name": case.files[i]["name"]} for i in shared if i < len(case.files or [])],
            "penalties": [_penalty_view(p, today) for p in case.penalties if p.status in ("given", "approved")
                          and p.kind != "subsistence"],
            "can_reply": case.stage in ("show_cause", "decision") and not replied
                         and any(e.kind == "show_cause" for e in case.events),
            "can_appeal": case.stage == "penalty" and not appealed and bool(case.appeal_due)
                          and today <= case.appeal_due}


def mine(db: Session, user: Employee) -> list[dict]:
    """Open cases the person has been told about, and ones closed in the last 30 days."""
    since = datetime.utcnow() - timedelta(days=30)
    out = []
    for c in (db.query(DisciplineCase).execution_options(skip_scope=True)
              .filter(DisciplineCase.employee_id == user.id,
                      or_(DisciplineCase.stage != "closed", DisciplineCase.closed_at >= since))
              .order_by(DisciplineCase.created_at.desc())):
        if any(e.kind in SHARED for e in c.events):
            out.append(mine_view(db, c))
    return out


def told(db: Session, user: Employee) -> list[dict]:
    """Every case the person has been told about, as they see it (their data export)."""
    return [mine_view(db, c) for c in db.query(DisciplineCase).execution_options(skip_scope=True)
            .filter(DisciplineCase.employee_id == user.id).order_by(DisciplineCase.created_at)
            if any(e.kind in SHARED for e in c.events)]


def raised_by_me(db: Session, user: Employee) -> list[dict]:
    return [status_view(db, c) for c in db.query(DisciplineCase).execution_options(skip_scope=True)
            .filter(DisciplineCase.raised_by_id == user.id).order_by(DisciplineCase.created_at.desc()).limit(200)]


def register(db: Session, viewer: Employee, *, stage: str | None = None, category: str | None = None,
             q: str | None = None, location_id: int | None = None, open_only: bool = False) -> list[dict]:
    """The cases this HR handles (all their companies), or that name them as officer or appeal authority."""
    query = db.query(DisciplineCase).execution_options(skip_scope=True)
    if stage:
        query = query.filter(DisciplineCase.stage == stage)
    if open_only:
        query = query.filter(DisciplineCase.stage != "closed")
    if category:
        query = query.filter(DisciplineCase.category == category)
    rows = []
    for c in query.order_by(DisciplineCase.created_at.desc()).limit(2000):
        role = role_of(db, viewer, c)
        if role not in STAFF:
            continue
        emp = db.get(Employee, c.employee_id)
        if q and emp is not None and q.lower() not in f"{emp.name} {emp.employee_code or ''} {c.number}".lower():
            continue
        if location_id and (emp is None or emp.location_id != location_id):
            continue
        rows.append({**summary(db, c), "restricted": role == "handler" and _restricted(db, c)})   # §78 C
    return rows


def workbook(rows: list[dict]) -> bytes:
    from app.services.excel import Book
    b = Book()
    b.sheet("Cases", ["Case", "Person", "Code", "Department", "Category", "Stage", "Outcome", "Incident",
                      "Opened", "Age (days)", "Next", "Next date", "Suspended"],
            [[r["number"], (r["employee"] or {}).get("name"), (r["employee"] or {}).get("employee_code"),
              (r["employee"] or {}).get("department"), r["category_label"], r["stage_label"],
              r["outcome_label"] or "", r["incident_date"], (r["opened"] or "")[:10], r["age_days"],
              r["next_label"] or "", r["next_date"] or "", "Yes" if r["suspended"] else ""] for r in rows],
            "Disciplinary cases. Confidential: for the HR handling them.")
    return b.bytes()


# ─────────────────────────────────────────────────────────────── steps

def _event(db: Session, case: DisciplineCase, kind: str, by: Employee | None, text: str | None = None,
           data: dict | None = None, files: list | None = None, **kw) -> DisciplineEvent:
    e = DisciplineEvent(case_id=case.id, kind=kind, by_id=by.id if by else None, text=text, data=data or {},
                        files=files or [], **kw)
    db.add(e)
    db.flush()
    case.updated_at = datetime.utcnow()
    return e


def _tell(db: Session, ids, title: str, message: str, link: str, by: Employee | None = None,
          event: str | None = None, params: dict | None = None) -> None:
    from app.services.notification_service import notify
    for pid in {i for i in ids if i and (by is None or i != by.id)}:
        notify(db, pid, title=title, message=message, category="approval", link=link,
               created_by=by.id if by else None, commit=False, event=event, params=params)


def _hr_link(case: DisciplineCase) -> str:
    return f"/employment-relations?case={case.id}"


def _tell_person(db: Session, case: DisciplineCase, title: str, message: str, by: Employee | None,
                 event: str, params: dict | None = None) -> None:
    _tell(db, [case.employee_id], title, message, "/my-cases", by, event, {"number": case.number, **(params or {})})


def _letter(db: Session, case: DisciplineCase, kind: str, by: Employee, lang: str | None, x: dict):
    """The letter as a published, confidential document of the person; returns it."""
    from app.models.document import Document
    from app.routers.documents import DOCS_DIR
    from app.services import filestore, signature_service
    emp = db.get(Employee, case.employee_id)
    lang = lang if lang in letters.LANGS else letters.lang_for(emp)
    data = letters.pdf(db, case, kind, lang, by, x)
    name = f"discipline_letter_{emp.id}_{case.id}_{kind}_{datetime.utcnow():%Y%m%d%H%M%S}_{secrets.token_hex(4)}.pdf"
    path = os.path.join(DOCS_DIR, name)
    filestore.write(path, data)
    doc = Document(employee_id=emp.id, document_type="discipline_letter", filename=name, file_path=path,
                   created_by=by.id, status="published", published_at=datetime.utcnow(), published_by=by.id,
                   is_confidential=True, content_hash=signature_service.content_hash(data))
    db.add(doc)
    db.flush()
    return doc, lang


def _number(db: Session) -> str:
    year = date.today().year
    n = db.query(func.count(DisciplineCase.id)).execution_options(skip_scope=True).filter(
        DisciplineCase.number.like(f"DC-{year}-%")).scalar() or 0
    while True:
        n += 1
        num = f"DC-{year}-{n:04d}"
        if not db.query(DisciplineCase.id).execution_options(skip_scope=True).filter(
                DisciplineCase.number == num).first():
            return num


def create(db: Session, user: Employee, data: dict, files: list[tuple[str, bytes]] | None = None,
           request=None) -> DisciplineCase:
    from app.models.helpdesk import HelpTicket
    from app.models.hr_policy import HRPolicy
    from app.services import helpdesk, kpi_updates
    try:
        emp_id = int(data.get("employee_id"))
    except (TypeError, ValueError):
        raise _err("employee_id", "Who is it about?") from None
    emp = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == emp_id).first()
    if emp is None:
        raise _err("employee_id", "Who is it about?")
    if not emp.is_active:
        raise _err("employee_id", f"{emp.name} has left")
    if emp.id == user.id:
        raise HTTPException(403, "A case about you is raised by someone else")
    ticket = None
    if data.get("ticket_id"):
        ticket = db.get(HelpTicket, int(data["ticket_id"]))
        if ticket is None or not ticket.category.confidential or not helpdesk.is_handler(db, user, ticket):
            raise HTTPException(403, "Only the grievance committee raises a case from a grievance")
        raised_as = "committee"
    elif is_handler(db, user, emp):
        raised_as = "hr"
    elif emp.id in kpi_updates.under(db, user):
        raised_as = "manager"
    else:
        raise HTTPException(403, "You can raise a case only about people in your team")
    category = data.get("category")
    if category not in CATEGORIES:
        raise _err("category", "Pick a category")
    incident = _date(data, "incident_date")
    if incident > date.today():
        raise _err("incident_date", "Not a day in the future")
    if incident < date.today() - timedelta(days=730):
        raise _err("incident_date", "Within the last two years")
    description = _text(data, "description", 10, 5000, "What happened (at least 10 characters)")
    witnesses = []
    for w in (data.get("witnesses") or [])[:10]:
        w = w if isinstance(w, dict) else {"name": w}
        wid = w.get("employee_id")
        we = db.get(Employee, int(wid)) if wid else None
        name = we.name if we else str(w.get("name") or "").strip()[:120]
        if name:
            witnesses.append({"employee_id": we.id if we else None, "name": name})
    pol = None
    if data.get("policy_id"):
        pol = db.get(HRPolicy, int(data["policy_id"]))
        if pol is None:
            raise _err("policy_id", "Pick a policy")
    case = DisciplineCase(number=_number(db), employee_id=emp.id, raised_by_id=user.id, raised_as=raised_as,
                          ticket_id=ticket.id if ticket else None, category=category, incident_date=incident,
                          place=_text(data, "place", 0, 200), description=description, witnesses=witnesses,
                          files=[], policy_id=pol.id if pol else None,
                          policy_version=str(pol.version)[:20] if pol and pol.version is not None else None,
                          clause=_text(data, "clause", 0, 2000), country=country_of(db, emp), stage="review")
    db.add(case)
    db.flush()
    case.files = store_files(files or [], f"case{case.id}")
    _event(db, case, "raised", user, data={"as": raised_as})
    db.commit()
    log_action(db, "discipline_case_raised", user.id, {"case": case.number, "employee_id": emp.id, "as": raised_as},
               request=request, resource_type="discipline_case", resource_id=case.id)
    _tell(db, case_handlers(db, case, emp), f"New disciplinary case: {emp.name}",
          f"{case.number} · {CATEGORIES[category]} · raised by {user.name}", _hr_link(case), user)
    db.commit()
    return case


def add_evidence(db: Session, hr: Employee, case: DisciplineCase, files, request=None) -> DisciplineCase:
    if case.stage == "closed":
        raise HTTPException(409, "The case is closed")
    new = store_files(files or [], f"case{case.id}")
    if not new:
        raise _err("files", "Add a file")
    case.files = [*(case.files or []), *new]
    _event(db, case, "evidence", hr, data={"names": [f["name"] for f in new]})
    db.commit()
    return case


def _need(case: DisciplineCase, *stages: str) -> None:
    if case.stage not in stages:
        raise HTTPException(409, f"The case is at {STAGES.get(case.stage, case.stage)}")


def _close(db: Session, case: DisciplineCase, outcome: str) -> None:
    case.stage, case.outcome, case.closed_at = "closed", outcome, datetime.utcnow()
    if case.suspended_from and not case.suspended_to:
        case.suspended_to = max(date.today(), case.suspended_from)


def review(db: Session, hr: Employee, case: DisciplineCase, data: dict, request=None) -> DisciplineCase:
    """Close it with no case, or record counselling and close it (no letter unless asked)."""
    _need(case, "review")
    action = data.get("action")
    if action not in ("no_case", "counsel"):
        raise _err("action", "No case, or counselled")
    text = _text(data, "text", 3 if action == "counsel" else 0, 3000, "What was said")
    if action == "counsel":
        ev = _event(db, case, "counselled", hr, text)
        if data.get("letter"):
            doc, lang = _letter(db, case, "closed", hr, data.get("lang"), {"outcome": "counselled"})
            ev.document_id, ev.lang = doc.id, lang
            _tell_person(db, case, "A letter from HR", f"Case {case.number}: open My Cases to read it.", hr,
                         "discipline_letter")
        _close(db, case, "counselled")
    else:
        _event(db, case, "closed", hr, text, {"outcome": "no_case"})
        _close(db, case, "no_case")
    _tell(db, [case.raised_by_id], f"Case {case.number} closed", OUTCOMES[case.outcome], "/employment-relations", hr)
    db.commit()
    log_action(db, "discipline_case_reviewed", hr.id, {"case": case.number, "outcome": case.outcome},
               request=request, resource_type="discipline_case", resource_id=case.id)
    return case


def show_cause(db: Session, hr: Employee, case: DisciplineCase, data: dict, request=None) -> DisciplineCase:
    _need(case, "review", "show_cause", "decision")
    charges = _text(data, "charges", 10, 4000, "The charges (at least 10 characters)")
    s = settings(db)
    try:
        days = int(data.get("reply_days") or s["reply_days"])
    except (TypeError, ValueError):
        raise _err("reply_days", "Whole days") from None
    if not 1 <= days <= 30:
        raise _err("reply_days", "From 1 to 30 days")
    shared = sorted({int(i) for i in data.get("shared") or [] if str(i).isdigit() and int(i) < len(case.files or [])})
    case.reply_due = date.today() + timedelta(days=days)
    case.stage = "show_cause"
    doc, lang = _letter(db, case, "show_cause", hr, data.get("lang"), {"charges": charges})
    _event(db, case, "show_cause", hr, charges, {"shared": shared, "reply_due": case.reply_due.isoformat()},
           document_id=doc.id, lang=lang)
    _tell_person(db, case, "A letter from HR", f"Case {case.number}: a show-cause notice. Reply by "
                 f"{case.reply_due:%d %b %Y} in My Cases.", hr, "discipline_letter")
    db.commit()
    log_action(db, "discipline_show_cause", hr.id, {"case": case.number, "reply_due": case.reply_due.isoformat()},
               request=request, resource_type="discipline_case", resource_id=case.id)
    return case


def reply(db: Session, emp: Employee, case: DisciplineCase, data: dict, files=None, request=None) -> DisciplineCase:
    _need(case, "show_cause", "decision")
    if not any(e.kind == "show_cause" for e in case.events):
        raise HTTPException(409, "There is no notice to reply to")
    if any(e.kind == "reply" for e in case.events):
        raise HTTPException(409, "You have replied already")
    stored = store_files(files or [], f"case{case.id}-reply")
    text = _text(data, "text", 0 if stored else 3, 5000, "Write your reply")
    _event(db, case, "reply", emp, text, files=stored)
    case.stage = "decision"
    _tell(db, case_handlers(db, case, emp), f"Reply received: {emp.name}", f"Case {case.number}", _hr_link(case), emp)
    db.commit()
    log_action(db, "discipline_reply", emp.id, {"case": case.number, "files": len(stored)}, request=request,
               resource_type="discipline_case", resource_id=case.id)
    return case


def statement(db: Session, hr: Employee, case: DisciplineCase, data: dict, request=None) -> DisciplineCase:
    """The person's statement taken in person (or that they refused to give one)."""
    _need(case, "show_cause", "decision")
    _event(db, case, "statement", hr, _text(data, "text", 3, 5000, "Their statement"))
    case.stage = "decision"
    db.commit()
    return case


def decide(db: Session, hr: Employee, case: DisciplineCase, data: dict, request=None) -> DisciplineCase:
    """After the show-cause: accept the reply and close, a minor penalty, or an inquiry."""
    _need(case, "show_cause", "decision")
    if not any(e.kind == "show_cause" for e in case.events):
        raise HTTPException(409, "Send the show-cause notice first")
    answered = any(e.kind in ("reply", "statement") for e in case.events)
    if not answered and case.reply_due and case.reply_due >= date.today():
        raise HTTPException(409, f"Wait for the reply (due {case.reply_due:%d %b %Y}), or record their statement")
    case.stage = "decision"
    action = data.get("action")
    if action == "accept":
        ev = _event(db, case, "closed", hr, _text(data, "text", 0, 3000), {"outcome": "reply_accepted"})
        doc, lang = _letter(db, case, "closed", hr, data.get("lang"), {"outcome": "reply_accepted"})
        ev.document_id, ev.lang = doc.id, lang
        _close(db, case, "reply_accepted")
        _tell_person(db, case, "A letter from HR", f"Case {case.number}: open My Cases to read it.", hr,
                     "discipline_letter")
    elif action == "inquiry":
        officer = db.get(Employee, int(data.get("officer_id") or 0))
        if officer is None or not officer.is_active or officer.id == case.employee_id:
            raise _err("officer_id", "Pick the inquiry officer (not the person)")
        at = _when(data, "hearing_at")
        if at.date() < date.today():
            raise _err("hearing_at", "A date from today")
        where = _text(data, "where", 0, 200)
        case.inquiry_officer_id, case.co_worker = officer.id, _text(data, "co_worker", 0, 120)
        case.stage = "inquiry"
        doc, lang = _letter(db, case, "inquiry", hr, data.get("lang"), {"officer": officer.name, "hearing": at,
                                                                        "where": where})
        _event(db, case, "inquiry", hr, _text(data, "text", 0, 3000), {"officer": officer.name},
               document_id=doc.id, lang=lang)
        _event(db, case, "hearing", hr, where, {"where": where}, hearing_at=at)
        _tell_person(db, case, "A letter from HR", f"Case {case.number}: an inquiry; first hearing {at:%d %b %Y, %H:%M}.",
                     hr, "discipline_letter")
        _tell(db, [officer.id], f"You are the inquiry officer: {case.number}",
              f"First hearing {at:%d %b %Y, %H:%M}", _hr_link(case), hr)
    elif action == "penalty":
        db.commit()
        return give_penalty(db, hr, case, data, request)
    else:
        raise _err("action", "Accept the reply, a penalty, or an inquiry")
    db.commit()
    log_action(db, "discipline_decided", hr.id, {"case": case.number, "action": action}, request=request,
               resource_type="discipline_case", resource_id=case.id)
    return case


def hearing(db: Session, user: Employee, case: DisciplineCase, data: dict, request=None) -> DisciplineCase:
    _need(case, "inquiry")
    at = _when(data, "hearing_at")
    if at.date() < date.today():
        raise _err("hearing_at", "A date from today")
    where = _text(data, "where", 0, 200)
    _event(db, case, "hearing", user, _text(data, "text", 0, 1000), {"where": where}, hearing_at=at)
    _tell_person(db, case, f"Hearing on {at:%d %b %Y, %H:%M}", f"Case {case.number}. Open My Cases for the details.",
                 user, "discipline_hearing", {"when": f"{at:%d %b %Y, %H:%M}"})
    _tell(db, [case.inquiry_officer_id, *case_handlers(db, case)],
          f"Hearing on {at:%d %b %Y, %H:%M}", f"Case {case.number}", _hr_link(case), user)
    db.commit()
    return case


def minutes(db: Session, user: Employee, case: DisciplineCase, data: dict, files=None, kind: str = "minutes",
            request=None) -> DisciplineCase:
    """The minutes of a hearing, or the officer's findings (kind "findings", with proved / partly / not proved)."""
    _need(case, "inquiry")
    stored = store_files(files or [], f"case{case.id}-{kind}")
    text = _text(data, "text", 0 if stored else 3, 8000, "Write them, or add the file")
    extra = {}
    if kind == "findings":
        if data.get("proved") not in ("proved", "partly", "not_proved"):
            raise _err("proved", "Proved, partly proved or not proved")
        extra["proved"] = data["proved"]
    _event(db, case, kind, user, text, extra, stored)
    if kind == "findings":
        _tell(db, case_handlers(db, case), f"Findings in: {case.number}",
              {"proved": "Proved", "partly": "Partly proved", "not_proved": "Not proved"}[extra["proved"]],
              _hr_link(case), user)
    db.commit()
    return case


def note(db: Session, user: Employee, case: DisciplineCase, data: dict, files=None) -> DisciplineCase:
    stored = store_files(files or [], f"case{case.id}-note")
    _event(db, case, "note", user, _text(data, "text", 0 if stored else 2, 5000, "Write the note"), files=stored)
    db.commit()
    return case


# ─────────────────────────────────────────────────────────────── suspension

def suspend(db: Session, hr: Employee, case: DisciplineCase, data: dict, request=None) -> DisciplineCase:
    _need(case, "show_cause", "decision", "inquiry")
    if case.suspended_from:
        raise HTTPException(409, "Already suspended in this case")
    start = _date(data, "start")
    if start < date.today() - timedelta(days=7):
        raise _err("start", "From today, or at most a week back")
    case.suspended_from, case.suspended_to = start, None
    doc, lang = _letter(db, case, "suspension", hr, data.get("lang"), {"start": start})
    _event(db, case, "suspension", hr, _text(data, "text", 0, 2000), {"start": start.isoformat()},
           document_id=doc.id, lang=lang)
    _tell_person(db, case, "A letter from HR", f"Case {case.number}: suspension from {start:%d %b %Y}.", hr,
                 "discipline_letter")
    if case.country == "IN":
        _tell(db, case_handlers(db, case), f"Subsistence allowance to approve: {case.number}",
              "An HR Head approves it; then it reaches payroll each month.", _hr_link(case), hr)
    db.commit()
    log_action(db, "discipline_suspended", hr.id, {"case": case.number, "from": start.isoformat()}, request=request,
               resource_type="discipline_case", resource_id=case.id)
    return case


def approve_suspension(db: Session, hr: Employee, case: DisciplineCase, request=None) -> DisciplineCase:
    if not case.suspended_from or case.suspension_approved_by:
        raise HTTPException(409, "Nothing to approve")
    by = next((e.by_id for e in case.events if e.kind == "suspension"), None)
    _hr_head(db, hr, case, by)
    case.suspension_approved_by = hr.id
    _event(db, case, "suspension_approved", hr)
    db.commit()
    sync_subsistence(db, case)
    log_action(db, "discipline_subsistence_approved", hr.id, {"case": case.number}, request=request,
               resource_type="discipline_case", resource_id=case.id)
    return case


def end_suspension(db: Session, hr: Employee, case: DisciplineCase, data: dict, request=None) -> DisciplineCase:
    if not case.suspended_from or case.suspended_to:
        raise HTTPException(409, "Not suspended now")
    end = _date(data, "end")
    if end < case.suspended_from:
        raise _err("end", "On or after the start")
    case.suspended_to = end
    doc, lang = _letter(db, case, "suspension_end", hr, data.get("lang"), {"end": end, "back": end + timedelta(days=1)})
    _event(db, case, "suspension_end", hr, None, {"end": end.isoformat()}, document_id=doc.id, lang=lang)
    _tell_person(db, case, "A letter from HR", f"Case {case.number}: your suspension ends {end:%d %b %Y}.", hr,
                 "discipline_letter")
    db.commit()
    sync_subsistence(db, case)
    return case


def delay(db: Session, hr: Employee, case: DisciplineCase, data: dict) -> DisciplineCase:
    """Days of the inquiry's delay the person caused (their subsistence allowance stays at the first rate)."""
    try:
        days = int(data.get("days"))
    except (TypeError, ValueError):
        raise _err("days", "Whole days") from None
    if not 1 <= days <= 365:
        raise _err("days", "From 1 to 365")
    case.worker_delay_days = (case.worker_delay_days or 0) + days
    _event(db, case, "delay", hr, _text(data, "text", 3, 1000, "What caused it"), {"days": days})
    db.commit()
    return case


def suspended_on(db: Session, employee_id: int, day: date) -> bool:
    """Suspended that day: during an inquiry, or as a penalty."""
    q = db.query(DisciplineCase.id).execution_options(skip_scope=True).filter(
        DisciplineCase.employee_id == employee_id, DisciplineCase.suspended_from.isnot(None),
        DisciplineCase.suspended_from <= day,
        or_(DisciplineCase.suspended_to.is_(None), DisciplineCase.suspended_to >= day))
    if q.first():
        return True
    return db.query(DisciplinePenalty.id).execution_options(skip_scope=True).filter(
        DisciplinePenalty.employee_id == employee_id, DisciplinePenalty.kind == "suspension",
        DisciplinePenalty.status == "given", DisciplinePenalty.starts_on <= day,
        DisciplinePenalty.ends_on >= day).first() is not None


def refuse_if_suspended(db: Session, emp: Employee, day: date) -> None:
    if suspended_on(db, emp.id, day):
        raise HTTPException(409, f"{emp.name} is suspended: no punches or gate passes")


def _sa_days(db: Session, case: DisciplineCase, start: date, end: date, s: dict) -> float:
    """Paid days added back for a month: each unpaid (absent) day of the suspension at its rate."""
    from app.services import attendance_status
    emp = db.get(Employee, case.employee_id)
    days = attendance_status.statuses_for_range_many(db, [emp], start, end).get(emp.id, {})
    total = 0.0
    for d, (st, _row) in days.items():
        if st.status != "absent":
            continue
        n = (d - case.suspended_from).days + 1
        first = n <= s["sa_first_days"] + (case.worker_delay_days or 0)
        total += (s["sa_first_pct"] if first else s["sa_after_pct"]) / 100
    return round(total, 2)


def sync_subsistence(db: Session, case: DisciplineCase, today: date | None = None) -> int:
    """India: the subsistence allowance of an approved suspension, as paid days added back in each month's
    payroll (not in a month already final). Returns the lines changed."""
    from app.models.pay_inputs import PayDayAdjustment
    from app.services.monthly_inputs import days_refused, final_record
    if case.country != "IN" or not case.suspended_from or not case.suspension_approved_by:
        return 0
    emp = db.get(Employee, case.employee_id)
    if days_refused(emp):
        return 0
    today = today or date.today()
    s = settings(db)
    last = min(case.suspended_to or today, today)
    changed = 0
    y, m = case.suspended_from.year, case.suspended_from.month
    while (y, m) <= (last.year, last.month):
        start = max(case.suspended_from, date(y, m, 1))
        end = min(last, date(y, m, calendar.monthrange(y, m)[1]))
        line = next((p for p in case.penalties if p.kind == "subsistence" and p.year == y and p.month == m), None)
        if final_record(db, emp.id, y, m) is None:
            want = _sa_days(db, case, start, end, s)
            had = float(line.days or 0) if line else 0.0
            if want != had:
                adj = (db.query(PayDayAdjustment).filter(PayDayAdjustment.employee_id == emp.id,
                                                         PayDayAdjustment.year == y, PayDayAdjustment.month == m)
                       .first())
                reason = f"Subsistence allowance, case {case.number}"
                if adj is None:
                    adj = PayDayAdjustment(employee_id=emp.id, year=y, month=m, days=0, reason=reason,
                                           source="discipline", created_by=case.suspension_approved_by)
                    db.add(adj)
                elif reason not in adj.reason:
                    adj.reason = f"{adj.reason}; {reason}"[:200]
                adj.days = round(float(adj.days or 0) - had + want, 2)
                db.flush()
                if line is None:
                    line = DisciplinePenalty(case_id=case.id, employee_id=emp.id, kind="subsistence", year=y, month=m,
                                             status="approved", approved_by=case.suspension_approved_by,
                                             approved_at=datetime.utcnow())
                    db.add(line)
                    case.penalties.append(line)
                line.days, line.pay_ref = want, {"table": "pay_day_adjustments", "id": adj.id}
                changed += 1
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    db.commit()
    return changed


# ─────────────────────────────────────────────────────────────── penalties

def _next_open_month(db: Session, employee_id: int, start: date) -> tuple[int, int]:
    from app.services.monthly_inputs import next_open_month
    return next_open_month(db, employee_id, start)


def _penalty(db: Session, hr: Employee, case: DisciplineCase, data: dict) -> tuple[DisciplinePenalty, dict]:
    """A penalty row (not saved) and what its letter says."""
    from app.services import exits
    kind = data.get("kind")
    if kind not in penalty_kinds(case.country):
        raise _err("kind", f"Not a penalty here ({case.country})")
    s, today = settings(db), date.today()
    emp = db.get(Employee, case.employee_id)
    p = DisciplinePenalty(case_id=case.id, employee_id=emp.id, kind=kind, status="given", proposed_by=hr.id,
                          note=_text(data, "note", 0, 500))
    x: dict = {}
    if kind in WARNINGS:
        p.expires_on = _add_months(today, s["warning_months"])
        x["until"] = p.expires_on
    elif kind == "fine":
        try:
            amount = round(float(data.get("amount")), 2)
        except (TypeError, ValueError):
            raise _err("amount", "An amount") from None
        cap = round(s["fine_days"] * _day_pay(emp), 2)
        if amount <= 0 or (cap and amount > cap):
            raise _err("amount", f"More than 0 and at most {cap:,.2f} ({s['fine_days']} days' pay)")
        p.amount, p.status = amount, "proposed"
        p.year, p.month = _next_open_month(db, emp.id, today)
        ent_cur = "AED" if case.country == "AE" else "INR"
        x.update(amount=f"{ent_cur} {amount:,.2f}", month=date(p.year, p.month, 1).strftime("%B %Y"))
    elif kind == "suspension":
        limit = s["suspension_days"].get(case.country, s["suspension_days"]["IN"])
        try:
            days = int(data.get("days"))
        except (TypeError, ValueError):
            raise _err("days", "Whole days") from None
        if not 1 <= days <= limit:
            raise _err("days", f"From 1 to {limit} days here")
        start = _date(data, "start")
        if start < today:
            raise _err("start", "From today")
        p.days, p.starts_on, p.ends_on = days, start, start + timedelta(days=days - 1)
        x.update(days=days, start=p.starts_on, end=p.ends_on)
    elif kind in ("stop_increment", "stop_promotion"):
        try:
            months = int(data.get("months") or 12)
        except (TypeError, ValueError):
            raise _err("months", "Whole months") from None
        if not 1 <= months <= 36:
            raise _err("months", "From 1 to 36 months")
        p.expires_on = _add_months(today, months)
        x["until"] = p.expires_on
    elif kind == "termination":
        last = _date(data, "last_day")
        if last < today:
            raise _err("last_day", "From today")
        exits.start_by_hr(db, hr, emp, "termination", f"Disciplinary case {case.number}", last)
        p.ends_on = last
        x["end"] = last
    return p, x


def give_penalty(db: Session, hr: Employee, case: DisciplineCase, data: dict, request=None) -> DisciplineCase:
    _need(case, "decision", "inquiry")
    if not any(e.kind == "show_cause" for e in case.events):
        raise HTTPException(409, "No penalty without written charges: send the show-cause notice first")
    kind = data.get("kind")
    findings = any(e.kind == "findings" for e in case.events)
    if case.stage == "decision" and kind not in MINOR:
        raise HTTPException(409, "This penalty needs an inquiry first")
    if case.stage == "inquiry" and not findings:
        raise HTTPException(409, "Record the inquiry officer's findings first")
    if case.country == "AE" and not any(e.kind in ("reply", "statement") for e in case.events):
        raise HTTPException(409, "UAE: the person's statement is needed first (their reply, or record it)")
    reason = _text(data, "reason", 10, 4000, "Why (the record of the investigation, at least 10 characters)")
    authority = None
    if data.get("appeal_authority_id"):
        authority = db.get(Employee, int(data["appeal_authority_id"]))
        if authority is None or not authority.is_active or authority.id == case.employee_id:
            raise _err("appeal_authority_id", "Pick who hears an appeal (not the person)")
    p, px = _penalty(db, hr, case, data)
    db.add(p)
    case.penalties.append(p)
    db.flush()
    s = settings(db)
    lang = data.get("lang") if data.get("lang") in letters.LANGS else letters.lang_for(db.get(Employee, case.employee_id))
    x = {"after_inquiry": case.stage == "inquiry", "days": s["appeal_days"],
         "authority": authority.name if authority else None, "penalty": letters.penalty_text(lang, p.kind, **px)}
    case.appeal_authority_id = authority.id if authority else None
    case.appeal_due = date.today() + timedelta(days=s["appeal_days"])
    case.stage, case.outcome = "penalty", ("terminated" if p.kind == "termination" else "penalty")
    doc, lang = _letter(db, case, "penalty", hr, lang, x)
    _event(db, case, "penalty", hr, reason, {"penalty_id": p.id, "kind": p.kind}, document_id=doc.id, lang=lang)
    _tell_person(db, case, "A letter from HR", f"Case {case.number}: the decision. You may appeal until "
                 f"{case.appeal_due:%d %b %Y}.", hr, "discipline_letter")
    if p.status == "proposed":
        _tell(db, case_handlers(db, case), f"Fine to approve: {case.number}",
              f"{p.amount:,.2f} · an HR Head approves it before payroll", _hr_link(case), hr)
    if authority:
        _tell(db, [authority.id], f"You hear any appeal: {case.number}",
              f"Until {case.appeal_due:%d %b %Y}", _hr_link(case), hr)
    db.commit()
    log_action(db, "discipline_penalty", hr.id, {"case": case.number, "kind": p.kind, "amount": p.amount,
                                                 "days": p.days}, request=request, resource_type="discipline_case",
               resource_id=case.id)
    return case


def decide_penalty(db: Session, hr: Employee, p: DisciplinePenalty, approve: bool, data: dict,
                   request=None) -> DisciplineCase:
    """The HR Head approves a fine (a deduction in the next open payroll month) or refuses it."""
    from app.models.compliance import PayDeduction
    case = p.case
    if p.status != "proposed":
        raise HTTPException(409, "Nothing to approve")
    _hr_head(db, hr, case, p.proposed_by)
    if approve:
        p.year, p.month = _next_open_month(db, p.employee_id, date(p.year, p.month, 1))
        d = PayDeduction(employee_id=p.employee_id, year=p.year, month=p.month, kind="fine", amount=p.amount,
                         note=f"Fine, case {case.number}", source="discipline", created_by=hr.id)
        db.add(d)
        db.flush()
        p.status, p.approved_by, p.approved_at = "approved", hr.id, datetime.utcnow()
        p.pay_ref = {"table": "pay_deductions", "id": d.id}
        _event(db, case, "penalty_approved", hr, None, {"penalty_id": p.id, "year": p.year, "month": p.month})
    else:
        p.status = "cancelled"
        _event(db, case, "penalty_refused", hr, _text(data, "text", 3, 1000, "Why"), {"penalty_id": p.id})
    db.commit()
    log_action(db, "discipline_fine_" + ("approved" if approve else "refused"), hr.id,
               {"case": case.number, "amount": p.amount}, request=request, resource_type="discipline_case",
               resource_id=case.id)
    return case


def _undo(db: Session, p: DisciplinePenalty) -> str | None:
    """Cancel a penalty; what HR still does by hand, if anything."""
    from app.models.compliance import PayDeduction
    from app.services.monthly_inputs import final_record
    left = None
    if p.kind == "fine" and p.pay_ref:
        d = db.get(PayDeduction, p.pay_ref.get("id"))
        if d is not None and final_record(db, d.employee_id, d.year, d.month) is None:
            db.delete(d)
        elif d is not None:
            left = "The fine was already paid: refund it as an earning"
    if p.kind == "termination":
        left = "Withdraw the exit in Exits"
    p.status = "cancelled"
    return left


def appeal(db: Session, emp: Employee, case: DisciplineCase, data: dict, files=None, request=None) -> DisciplineCase:
    _need(case, "penalty")
    if any(e.kind == "appeal" for e in case.events):
        raise HTTPException(409, "You have appealed already")
    if not case.appeal_due or date.today() > case.appeal_due:
        raise HTTPException(409, "The time to appeal has passed")
    stored = store_files(files or [], f"case{case.id}-appeal")
    _event(db, case, "appeal", emp, _text(data, "text", 10, 5000, "Your appeal (at least 10 characters)"),
           files=stored)
    case.stage = "appeal"
    _tell(db, [case.appeal_authority_id, *case_handlers(db, case, emp)], f"Appeal: {emp.name}", f"Case {case.number}",
          _hr_link(case), emp)
    db.commit()
    log_action(db, "discipline_appeal", emp.id, {"case": case.number}, request=request,
               resource_type="discipline_case", resource_id=case.id)
    return case


def decide_appeal(db: Session, user: Employee, case: DisciplineCase, data: dict, request=None) -> DisciplineCase:
    _need(case, "appeal")
    result = data.get("result")
    if result not in ("upheld", "modified", "set_aside"):
        raise _err("result", "Upheld, changed or set aside")
    text = _text(data, "text", 10, 4000, "Why (at least 10 characters)")
    open_p = [p for p in case.penalties if p.status in ("given", "proposed", "approved") and p.kind != "subsistence"]
    left, x = [], {"result": result, "authority": user.name}
    lang = data.get("lang") if data.get("lang") in letters.LANGS else letters.lang_for(db.get(Employee, case.employee_id))
    if result in ("modified", "set_aside"):
        for p in open_p:
            if (w := _undo(db, p)):
                left.append(w)
    if result == "modified":
        p, px = _penalty(db, user, case, data)
        db.add(p)
        case.penalties.append(p)
        db.flush()
        x["penalty"] = letters.penalty_text(lang, p.kind, **px)
        if p.status == "proposed":
            _tell(db, case_handlers(db, case), f"Fine to approve: {case.number}",
                  f"{p.amount:,.2f}", _hr_link(case), user)
    doc, lang = _letter(db, case, "appeal", user, lang, x)
    _event(db, case, "appeal_outcome", user, text, {"result": result, "left": left}, document_id=doc.id, lang=lang)
    _close(db, case, "set_aside" if result == "set_aside" else case.outcome or "penalty")
    _tell_person(db, case, "A letter from HR", f"Case {case.number}: the decision on your appeal.", user,
                 "discipline_letter")
    db.commit()
    log_action(db, "discipline_appeal_decided", user.id, {"case": case.number, "result": result}, request=request,
               resource_type="discipline_case", resource_id=case.id)
    return case


def close(db: Session, hr: Employee, case: DisciplineCase, data: dict, request=None) -> DisciplineCase:
    """Close an open case: withdrawn, or not proved (after an inquiry). The person gets a letter if they knew."""
    if case.stage in ("closed", "appeal"):
        raise HTTPException(409, "Decide the appeal, or it is closed already")
    outcome = data.get("outcome")
    if outcome not in ("withdrawn", "no_case"):
        raise _err("outcome", "Withdrawn, or not proved")
    if case.stage == "penalty":
        raise HTTPException(409, "A penalty is given: it closes when the appeal window ends")
    ev = _event(db, case, "closed", hr, _text(data, "text", 3, 3000, "Why"), {"outcome": outcome})
    if any(e.kind in SHARED for e in case.events if e.id != ev.id):
        doc, lang = _letter(db, case, "closed", hr, data.get("lang"), {"outcome": outcome})
        ev.document_id, ev.lang = doc.id, lang
        _tell_person(db, case, "A letter from HR", f"Case {case.number}: open My Cases to read it.", hr,
                     "discipline_letter")
    _close(db, case, outcome)
    _tell(db, [case.raised_by_id], f"Case {case.number} closed", OUTCOMES[outcome], "/employment-relations", hr)
    db.commit()
    sync_subsistence(db, case)
    log_action(db, "discipline_case_closed", hr.id, {"case": case.number, "outcome": outcome}, request=request,
               resource_type="discipline_case", resource_id=case.id)
    return case


def acknowledge(db: Session, emp: Employee, case: DisciplineCase, event_id: int, request=None) -> DisciplineCase:
    ev = next((e for e in case.events if e.id == event_id), None)
    if ev is None or ev.document_id is None or ev.kind not in SHARED:
        raise HTTPException(404, "Letter not found")
    if ev.acknowledged_at is None:
        ev.acknowledged_at = datetime.utcnow()
        db.commit()
        log_action(db, "discipline_letter_acknowledged", emp.id, {"case": case.number, "event": ev.id},
                   request=request, resource_type="discipline_case", resource_id=case.id)
    return case


def can_read_letter(db: Session, user: Employee, doc) -> bool:
    """A disciplinary letter: the person, and the case's handlers, officer and appeal authority."""
    if doc.employee_id == user.id:
        return True
    ev = db.query(DisciplineEvent).filter(DisciplineEvent.document_id == doc.id).first()
    return ev is not None and role_of(db, user, ev.case) in STAFF


def hidden_letters(db: Session, user: Employee | None) -> list:
    """§78 C: the letters of cases restricted to other HR: (id, filename)."""
    from app.models.document import Document
    from app.services import case_access
    return (db.query(Document.id, Document.filename).execution_options(skip_scope=True)
            .join(DisciplineEvent, DisciplineEvent.document_id == Document.id)
            .filter(DisciplineEvent.case_id.in_(case_access.hidden_ids(db, "discipline", user))).all())


def increment_stopped(db: Session, today: date | None = None) -> set[int]:
    today = today or date.today()
    return {i for (i,) in db.query(DisciplinePenalty.employee_id).execution_options(skip_scope=True).filter(
        DisciplinePenalty.kind == "stop_increment", DisciplinePenalty.status == "given",
        DisciplinePenalty.expires_on >= today)}


# ─────────────────────────────────────────────────────────────── the Inbox, the calendar, the daily job

def inbox_items(db: Session, user: Employee) -> list[dict]:
    from app.services.inbox import _iso as iso
    out = []
    for c in (db.query(DisciplineCase).execution_options(skip_scope=True)
              .filter(DisciplineCase.employee_id == user.id, DisciplineCase.stage != "closed")):
        replied = any(e.kind == "reply" for e in c.events)
        if c.stage == "show_cause" and not replied:
            out.append({"kind": "discipline_mine", "id": c.id, "title": f"Reply to notice {c.number}",
                        "subtitle": f"By {c.reply_due:%d %b %Y}" if c.reply_due else "", "employee": None,
                        "created_at": iso(c.updated_at), "overdue": bool(c.reply_due and c.reply_due < date.today()),
                        "link": "/my-cases", "actions": []})
        unsigned = [e for e in c.events if e.document_id and e.kind in SHARED and not e.acknowledged_at]
        if unsigned:
            out.append({"kind": "discipline_mine", "id": c.id, "title": f"Letter to sign for: {c.number}",
                        "subtitle": EVENT_LABELS.get(unsigned[-1].kind, ""), "employee": None,
                        "created_at": iso(unsigned[-1].at), "overdue": False, "link": "/my-cases", "actions": []})
    if user.role != "admin" and not db.query(DisciplineCase.id).filter(
            or_(DisciplineCase.inquiry_officer_id == user.id, DisciplineCase.appeal_authority_id == user.id)).first():
        return out
    for c in (db.query(DisciplineCase).execution_options(skip_scope=True)
              .filter(DisciplineCase.stage.in_(("review", "show_cause", "decision", "inquiry", "penalty", "appeal")))):
        role = role_of(db, user, c)
        if role not in STAFF:
            continue
        emp = db.get(Employee, c.employee_id)
        person = {"id": emp.id, "name": emp.name, "employee_code": emp.employee_code} if emp else None
        what = None
        if role == "handler" and c.stage == "review":
            what = "New case to review"
        elif role == "handler" and c.stage == "decision":
            what = "Reply in: decide"
        elif role == "handler" and c.stage == "show_cause" and c.reply_due and c.reply_due < date.today():
            what = "No reply by the date: decide"
        elif role in ("handler", "authority") and c.stage == "appeal":
            what = "Appeal to decide"
        if role == "handler":
            if any(p.status == "proposed" for p in c.penalties):
                what = "Fine to approve"
            elif c.suspended_from and not c.suspension_approved_by and c.country == "IN":
                what = "Subsistence allowance to approve"
        if what:
            out.append({"kind": "discipline", "id": c.id, "title": f"{what}: {c.number}",
                        "subtitle": CATEGORIES.get(c.category, c.category), "employee": person,
                        "created_at": iso(c.updated_at), "overdue": what.startswith("No reply"),
                        "link": _hr_link(c), "actions": []})
    return out


def hearings_for(db: Session, user: Employee, start: date, end: date) -> list[dict]:
    """Hearings this person attends: their own case, as the officer, or as a handler."""
    out = []
    a, b = datetime.combine(start, datetime.min.time()), datetime.combine(end + timedelta(days=1), datetime.min.time())
    for e in (db.query(DisciplineEvent).join(DisciplineCase).execution_options(skip_scope=True)
              .filter(DisciplineEvent.kind == "hearing", DisciplineEvent.hearing_at >= a,
                      DisciplineEvent.hearing_at < b, DisciplineCase.stage == "inquiry")):
        c = e.case
        if c.employee_id == user.id or c.inquiry_officer_id == user.id or role_of(db, user, c) == "handler":
            out.append({"id": e.id, "case": c.number, "at": e.hearing_at, "where": (e.data or {}).get("where"),
                        "link": "/my-cases" if c.employee_id == user.id else _hr_link(c)})
    return out


def daily(db: Session, today: date | None = None) -> dict:
    """Reply overdue, hearings tomorrow, suspensions near the 90th day, appeal windows ending; subsistence lines;
    cases with a penalty close when the appeal window has passed."""
    today = today or date.today()
    s = settings(db)
    out = {"alerts": 0, "closed": 0, "subsistence": 0}
    for c in db.query(DisciplineCase).execution_options(skip_scope=True).filter(DisciplineCase.stage != "closed").all():
        emp = db.get(Employee, c.employee_id)
        hs = case_handlers(db, c, emp) if emp else set()                 # §78 C: named HR on a restricted case
        if c.stage == "show_cause" and c.reply_due and c.reply_due + timedelta(days=1) == today \
                and not any(e.kind == "reply" for e in c.events):
            _tell(db, hs, f"No reply by the date: {c.number}", f"{emp.name}: decide on the record, or record their "
                  "statement", _hr_link(c))
            out["alerts"] += 1
        for e in c.events:
            if e.kind == "hearing" and e.hearing_at and e.hearing_at.date() == today + timedelta(days=1):
                _tell(db, [c.employee_id], f"Hearing tomorrow, {e.hearing_at:%H:%M}", f"Case {c.number}", "/my-cases",
                      event="discipline_hearing", params={"number": c.number, "when": f"{e.hearing_at:%d %b %Y, %H:%M}"})
                _tell(db, [c.inquiry_officer_id, *hs], f"Hearing tomorrow: {c.number}", f"{e.hearing_at:%d %b %Y, %H:%M}",
                      _hr_link(c))
                out["alerts"] += 1
        if c.suspended_from and not c.suspended_to \
                and (today - c.suspended_from).days + 1 == s["suspension_alert_days"]:
            _tell(db, hs, f"Suspended {s['suspension_alert_days']} days: {c.number}",
                  f"{emp.name}: after day {s['sa_first_days']} the allowance rises unless the delay is theirs",
                  _hr_link(c))
            out["alerts"] += 1
        if c.stage == "penalty" and c.appeal_due:
            if c.appeal_due == today:
                _tell(db, [c.employee_id], "Last day to appeal", f"Case {c.number}", "/my-cases",
                      event="discipline_appeal_ends", params={"number": c.number})
                out["alerts"] += 1
            elif c.appeal_due < today:
                _close(db, c, c.outcome or "penalty")
                out["closed"] += 1
        db.commit()
    for c in db.query(DisciplineCase).execution_options(skip_scope=True).filter(
            DisciplineCase.suspended_from.isnot(None), DisciplineCase.suspension_approved_by.isnot(None),
            or_(DisciplineCase.suspended_to.is_(None), DisciplineCase.suspended_to >= today - timedelta(days=40))):
        out["subsistence"] += sync_subsistence(db, c, today)
    return out
