"""
Phase 17 C: retention rules (the daily job). Each value is a setting HR can change (app_settings "retention").

  rejected candidates        deleted (with their files) N months after they were declined / dropped / expired
  unmatched face snapshots   camera pictures nobody was matched to: deleted (row and picture) after N days
  punch photos               the picture kept with a punch (selfie, camera, kiosk): deleted after N days
                             (selfie check-ins don't store a picture today; the rule covers any that do)
  people who left            N years after the last working day the personal data is anonymised: the name
                             becomes initials, the email an internal address; phone, address, emergency
                             contact, date of birth, bank details, custom fields, ID documents, letters'
                             files, profile requests, pre-boarding files and the face aliases are removed.
                             Pay, PF / ESI and tax records are KEPT (the statutory ids with them) ...
  pay and statutory records  ... until M years after the last working day: then payslips, the statutory row,
                             loans, deductions, settlements, allowances and tax declarations are deleted too
  the audit log              rows older than N years are trimmed (rows about people on legal hold are kept)

A legal hold (models/privacy.LegalHold) skips the person in every rule. Each person is done once
(retention_marks); every run is audited with counts only, never the removed values.

  preview(db, today)   what a run 30 days from now would remove (names for people), for HR to place holds
  run_daily(db, today) do it; returns the counts
"""
import json
import logging
import os
import secrets
import shutil
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.models.app_setting import AppSetting
from app.models.employee import NO_EMAIL_DOMAIN, Employee
from app.models.privacy import RetentionMark
from app.services.audit_service import log_action

log = logging.getLogger(__name__)
SETTINGS_KEY = "retention"
DEFAULTS = {"enabled": True, "rejected_candidate_months": 12, "unmatched_face_days": 30, "punch_photo_days": 90,
            "anonymise_after_years": 3, "pay_records_years": 8, "audit_log_years": 7}
LIMITS = {"rejected_candidate_months": (1, 120), "unmatched_face_days": (1, 3650), "punch_photo_days": (1, 3650),
          "anonymise_after_years": (1, 30), "pay_records_years": (1, 30),
          "audit_log_years": (7, 30)}                     # §66 phase 6: the database refuses a shorter cut
LABELS = {"rejected_candidate_months": "Rejected candidates (months)", "unmatched_face_days": "Unmatched face snapshots (days)",
          "punch_photo_days": "Punch photos (days)", "anonymise_after_years": "Anonymise people who left (years)",
          "pay_records_years": "Pay, PF / ESI and tax records (years)", "audit_log_years": "Audit log (years)"}
REJECTED = ("declined", "expired", "dropped")
PREVIEW_DAYS = 30


# ─────────────────────────────────────────────────────────────── settings

def settings_of(db: Session) -> dict:
    row = db.get(AppSetting, SETTINGS_KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    out = dict(DEFAULTS)
    for k, v in (saved or {}).items():
        if k == "enabled":
            out[k] = bool(v)
        elif k in LIMITS:
            try:
                out[k] = max(int(v), LIMITS[k][0]) if k == "audit_log_years" else int(v)
            except (TypeError, ValueError):
                pass
    return out


def save_settings(db: Session, user: Employee | None, changes: dict) -> dict:
    from fastapi import HTTPException
    cur = settings_of(db)
    for k, v in (changes or {}).items():
        if k == "enabled":
            cur[k] = bool(v)
            continue
        if k not in LIMITS:
            continue
        lo, hi = LIMITS[k]
        try:
            n = int(v)
        except (TypeError, ValueError):
            raise HTTPException(422, [{"loc": ["body", k], "msg": "A whole number", "type": "value_error"}])
        if not lo <= n <= hi:
            raise HTTPException(422, [{"loc": ["body", k], "msg": f"Between {lo} and {hi}", "type": "value_error"}])
        cur[k] = n
    if cur["pay_records_years"] < cur["anonymise_after_years"]:
        raise HTTPException(422, [{"loc": ["body", "pay_records_years"], "type": "value_error",
                                   "msg": "Pay records are kept at least as long as the personal data"}])
    row = db.get(AppSetting, SETTINGS_KEY)
    if row is None:
        db.add(AppSetting(key=SETTINGS_KEY, value=json.dumps(cur)))
    else:
        row.value = json.dumps(cur)
    db.commit()
    log_action(db, "retention_settings_changed", user.id if user else None,
               {k: cur[k] for k in changes if k in cur}, resource_type="retention")
    return cur


# ─────────────────────────────────────────────────────────────── dates

def _years_back(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year - years)
    except ValueError:                       # 29 February
        return d.replace(year=d.year - years, day=28)


def _months_back(d: date, months: int) -> date:
    y, m = divmod(d.year * 12 + (d.month - 1) - months, 12)
    import calendar
    return date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))


def _years_ahead(d: date, years: int) -> date:
    return _years_back(d, -years)


def _at(d: date) -> datetime:
    return datetime.combine(d, datetime.min.time())


def _q(db: Session, model):
    return db.query(model).execution_options(skip_scope=True)


def _remove(path: str | None) -> bool:
    if path and os.path.isfile(path):
        try:
            os.remove(path)
            return True
        except OSError as e:
            log.warning("retention: could not delete a file: %s", e)
    return False


def _held(db: Session) -> set[int]:
    from app.services.privacy import held_ids
    return held_ids(db)


def _marked(db: Session, kind: str) -> set[int]:
    return {r[0] for r in db.query(RetentionMark.employee_id).filter(RetentionMark.kind == kind)}


# ─────────────────────────────────────────────────────────────── who / what is due

def _rejected_candidates(db: Session, cutoff: date):
    from app.models.candidate import Candidate
    return (_q(db, Candidate).filter(Candidate.status.in_(REJECTED), Candidate.employee_id.is_(None),
                                     Candidate.updated_at < _at(cutoff)).all())


def _unmatched(db: Session, cutoff: date):
    from app.models.device import UnmatchedFace
    return _q(db, UnmatchedFace).filter(UnmatchedFace.status != "linked", UnmatchedFace.created_at < _at(cutoff)).all()


def _punch_photos(db: Session, cutoff: date, held: set):
    from app.models.attendance import AttendancePunch
    q = _q(db, AttendancePunch).filter(AttendancePunch.photo_path.isnot(None), AttendancePunch.created_at < _at(cutoff))
    return [p for p in q.all() if p.employee_id not in held]


def _leavers(db: Session, left_before: date):
    """People who left (inactive, a last working day) before this day."""
    return (_q(db, Employee).filter(Employee.is_active == False, Employee.last_working_day.isnot(None),  # noqa: E712
                                    Employee.last_working_day < left_before).order_by(Employee.last_working_day).all())


# ─────────────────────────────────────────────────────────────── the actions

def _delete_candidate(db: Session, c) -> int:
    """One rejected candidate with their offers, links, pre-boarding and files. Returns the files removed."""
    from app.models.candidate import CandidateLink, Offer
    from app.models.preboarding import CandidateFile, Preboarding
    from app.services import candidates as cand_svc
    from app.services import preboarding as pre_svc
    n = 0
    for f in _q(db, CandidateFile).filter(CandidateFile.candidate_id == c.id).all():
        n += _remove(pre_svc.file_path(f))
        db.delete(f)
    for o in _q(db, Offer).filter(Offer.candidate_id == c.id).all():
        if o.pdf_file:
            n += _remove(os.path.join(cand_svc.OFFERS_DIR, os.path.basename(o.pdf_file)))
    _q(db, CandidateLink).filter(CandidateLink.candidate_id == c.id).delete(synchronize_session=False)
    _q(db, Preboarding).filter(Preboarding.candidate_id == c.id).delete(synchronize_session=False)
    db.delete(c)                       # offers go with it (ORM cascade); messages / journeys cascade in the database
    return n


def _initials(name: str | None) -> str:
    parts = [p for p in (name or "").replace(".", " ").split() if p]
    return ".".join(p[0].upper() for p in parts[:4]) + "." if parts else "X."


def anonymise(db: Session, e: Employee) -> dict:
    """Remove a former employee's personal data (keeping pay and statutory records). Returns counts."""
    counts = {"fields": 0, "documents": 0, "files": 0, "requests": 0, "aliases": 0}
    personal = ("phone", "address", "emergency_contact", "date_of_birth", "gender", "custom", "device_user_id",
                "whatsapp_opt_in_at", "language")
    for k in personal:
        if getattr(e, k, None) not in (None, "", {}, []):
            counts["fields"] += 1
        setattr(e, k, None)
    e.name = _initials(e.name)
    e.email = f"anonymised-{e.id}@{NO_EMAIL_DOMAIN}"
    e.hashed_password = "!" + secrets.token_hex(16)            # no password matches it
    e.whatsapp_opt_in = False
    e.directory_show_phone = False
    e.show_birthday = False
    e.show_work_anniversary = False
    counts["fields"] += 2
    if e.photo_path:                                      # the profile photo
        from app.services import profile_photo
        counts["files"] += _remove(profile_photo.path(e))
        e.photo_path, e.photo_at = None, None
    try:
        from app.models.compliance import EmployeeStatutory
        s = _q(db, EmployeeStatutory).filter(EmployeeStatutory.employee_id == e.id).first()
        if s is not None:                                   # the bank goes; UAN / PF / ESIC / PAN stay with the pay records
            for k in ("bank_name", "bank_account", "bank_ifsc", "iban", "bank_routing_code"):
                if getattr(s, k, None):
                    counts["fields"] += 1
                setattr(s, k, None)
    except ImportError:
        pass
    from app.models.benefits import BenefitCard, Dependant      # 28 M: family members and e-cards
    for d in _q(db, Dependant).filter(Dependant.employee_id == e.id).all():
        d.name, d.date_of_birth, d.gender, d.document_id = "Removed", None, None, None
        counts["fields"] += 1
    for c in _q(db, BenefitCard).filter(BenefitCard.employee_id == e.id).all():
        counts["files"] += _remove(c.file_path)
        db.delete(c)
        counts["documents"] += 1
    from app.services import succession                         # §74: their places on succession slates go
    counts["requests"] += succession.on_anonymised(db, e.id)
    from app.models.org import EmployeeIdDocument
    from app.services import vault
    for d in _q(db, EmployeeIdDocument).filter(EmployeeIdDocument.employee_id == e.id).all():
        if d.file_stored:
            counts["files"] += _remove(vault.path(d.file_stored))
        db.delete(d)
        counts["documents"] += 1
    from app.models.document import Document
    for d in _q(db, Document).filter(Document.employee_id == e.id).all():
        if d.file_path:
            counts["files"] += _remove(d.file_path)
            d.file_path = ""
            counts["documents"] += 1
    try:
        from app.models.profile_change import ProfileChangeRequest
        from app.services import profile_changes
        for r in _q(db, ProfileChangeRequest).filter(ProfileChangeRequest.employee_id == e.id).all():
            if r.proof_stored:
                counts["files"] += _remove(profile_changes.proof_path(r))
            db.delete(r)
            counts["requests"] += 1
    except ImportError:
        pass
    try:                                                   # pre-boarding: their papers and face photos
        from app.models.candidate import Candidate
        from app.models.preboarding import CandidateFile, Preboarding
        from app.services import preboarding as pre_svc
        for c in _q(db, Candidate).filter(Candidate.employee_id == e.id).all():
            for f in _q(db, CandidateFile).filter(CandidateFile.candidate_id == c.id).all():
                counts["files"] += _remove(pre_svc.file_path(f))
                db.delete(f)
            for p in _q(db, Preboarding).filter(Preboarding.candidate_id == c.id).all():
                p.data = {}
            c.name, c.phone, c.email = e.name, "", None
    except ImportError:
        pass
    try:
        from app.models.device import FaceAlias
        counts["aliases"] += _q(db, FaceAlias).filter(FaceAlias.employee_id == e.id).delete(synchronize_session=False)
    except ImportError:
        pass
    from app.models.lms import LmsCompletion                    # §75: the e-mail / code the outside LMS sent
    _q(db, LmsCompletion).filter(LmsCompletion.employee_id == e.id).update({"external_user": None},
                                                                          synchronize_session=False)
    from app.models.attendance import AttendancePunch
    for p in _q(db, AttendancePunch).filter(AttendancePunch.employee_id == e.id, AttendancePunch.photo_path.isnot(None)):
        counts["files"] += _remove(p.photo_path)
        p.photo_path = None
    try:
        from app.routers.employees import EMPLOYEE_DOCS_DIR
        folder = os.path.join(EMPLOYEE_DOCS_DIR, str(e.id))
        if os.path.isdir(folder):
            counts["files"] += len(os.listdir(folder))
            shutil.rmtree(folder, ignore_errors=True)
    except ImportError:
        pass
    return counts


def purge_pay(db: Session, e: Employee, records_before: tuple[int, int] | None, everything: bool) -> dict:
    """Payslips of months before `records_before` (year, month); with `everything`, also the statutory row,
    loans, deductions, settlements, allowances and tax declarations (their proof files too)."""
    from app.models.payroll import PayrollRecord
    counts = {"payslips": 0, "statutory": 0}
    q = _q(db, PayrollRecord).filter(PayrollRecord.employee_id == e.id)
    if not everything and records_before is not None:
        y, m = records_before
        q = q.filter((PayrollRecord.year < y) | ((PayrollRecord.year == y) & (PayrollRecord.month < m)))
    counts["payslips"] = q.delete(synchronize_session=False)
    if not everything:
        return counts
    from app.models import compliance as cm
    for model in (cm.LoanRecovery, cm.EmployeeLoan, cm.PayDeduction, cm.FinalSettlement, cm.EmployeeAllowance,
                  cm.AirTicketPayout, cm.EmployeeStatutory):
        counts["statutory"] += _q(db, model).filter(model.employee_id == e.id).delete(synchronize_session=False)
    try:
        from app.models.tax import TaxDeclaration, TaxProof
        from app.services import tax_declarations
        decls = _q(db, TaxDeclaration).filter(TaxDeclaration.employee_id == e.id).all()
        for d in decls:
            for p in _q(db, TaxProof).filter(TaxProof.declaration_id == d.id).all():
                _remove(os.path.join(tax_declarations.FILES_DIR, os.path.basename(p.stored)))
                db.delete(p)
            db.delete(d)
            counts["statutory"] += 1
    except ImportError:
        pass
    return counts


# ─────────────────────────────────────────────────────────────── preview and run

def _plan(db: Session, today: date, cfg: dict) -> dict:
    """What is due on `today` (people with their legal holds, nothing done twice)."""
    held = _held(db)
    anonymised = _marked(db, "anonymised")
    purged = _marked(db, "pay_purged")
    to_anon = [e for e in _leavers(db, _years_back(today, cfg["anonymise_after_years"])) if e.id not in anonymised]
    pay_cut = _years_back(today, cfg["pay_records_years"])
    to_purge = [e for e in _leavers(db, pay_cut) if e.id not in purged]
    old_pay = [e for e in _leavers(db, today) if e.id not in purged and e.id not in {x.id for x in to_purge}]
    return {"held": held, "to_anon": to_anon, "to_purge": to_purge, "old_pay_people": old_pay,
            "pay_cut": pay_cut,
            "candidates": _rejected_candidates(db, _months_back(today, cfg["rejected_candidate_months"])),
            "unmatched": _unmatched(db, today - timedelta(days=cfg["unmatched_face_days"])),
            "photos": _punch_photos(db, today - timedelta(days=cfg["punch_photo_days"]), held),
            "audit_cut": _years_back(today, cfg["audit_log_years"])}


def _old_payslips(db: Session, people: list, pay_cut: date) -> int:
    from app.models.payroll import PayrollRecord
    if not people:
        return 0
    y, m = pay_cut.year, pay_cut.month
    return (_q(db, PayrollRecord).filter(PayrollRecord.employee_id.in_([e.id for e in people]),
                                         (PayrollRecord.year < y) | ((PayrollRecord.year == y) & (PayrollRecord.month < m)))
            .count())


def _audit_due(db: Session, cut: date, held: set) -> int:
    from app.models.audit_log import AuditLog
    q = _q(db, AuditLog).filter(AuditLog.timestamp < _at(cut))
    if held:
        q = q.filter(~((AuditLog.resource_type == "employee") & AuditLog.resource_id.in_([str(i) for i in held])))
    return q.count()


def preview(db: Session, today: date | None = None, days: int = PREVIEW_DAYS) -> dict:
    """What the job will have removed by `days` from now (default 30): counts, and the people by name
    (those on legal hold are listed but skipped)."""
    today = today or date.today()
    cfg = settings_of(db)
    p = _plan(db, today + timedelta(days=days), cfg)
    held = p["held"]

    def person(e, years):
        due = _years_ahead(e.last_working_day, years) if e.last_working_day else None
        return {"employee_id": e.id, "name": e.name, "employee_code": e.employee_code,
                "last_working_day": e.last_working_day.isoformat() if e.last_working_day else None,
                "due_on": due.isoformat() if due else None, "on_hold": e.id in held}
    return {
        "from": today.isoformat(), "to": (today + timedelta(days=days)).isoformat(), "settings": cfg,
        "anonymise": [person(e, cfg["anonymise_after_years"]) for e in p["to_anon"]],
        "pay_records": [person(e, cfg["pay_records_years"]) for e in p["to_purge"]],
        "counts": {
            "candidates": len(p["candidates"]), "unmatched_faces": len(p["unmatched"]), "punch_photos": len(p["photos"]),
            "anonymise": sum(1 for e in p["to_anon"] if e.id not in held),
            "pay_records_people": sum(1 for e in p["to_purge"] if e.id not in held),
            "old_payslips": _old_payslips(db, [e for e in p["old_pay_people"] if e.id not in held], p["pay_cut"]),
            "audit_logs": _audit_due(db, p["audit_cut"], held),
            "on_hold": len({e.id for e in p["to_anon"] + p["to_purge"]} & held)},
        "candidates": [{"id": c.id, "name": c.name, "status": c.status,
                        "since": c.updated_at.date().isoformat() if c.updated_at else None} for c in p["candidates"][:200]],
    }


def run_daily(db: Session, today: date | None = None) -> dict:
    """Apply every rule once; each step in its own transaction so one failure doesn't stop the rest."""
    today = today or date.today()
    cfg = settings_of(db)
    out = {"candidates": 0, "candidate_files": 0, "unmatched_faces": 0, "punch_photos": 0, "anonymised": 0,
           "payslips": 0, "pay_records_people": 0, "audit_logs": 0, "skipped_on_hold": 0, "errors": 0}
    if not cfg.get("enabled", True):
        return {**out, "disabled": True}
    p = _plan(db, today, cfg)
    held = p["held"]

    def step(fn, *a):
        try:
            r = fn(*a)
            db.commit()
            return r
        except Exception as exc:                      # keep going; the next run tries again
            db.rollback()
            out["errors"] += 1
            log.exception("retention step failed: %s", exc)
            return None

    for c in p["candidates"]:
        n = step(_delete_candidate, db, c)
        if n is not None:
            out["candidates"] += 1
            out["candidate_files"] += n

    def unmatched(u):
        _remove(u.photo_path)
        db.delete(u)
        return True
    for u in p["unmatched"]:
        if step(unmatched, u):
            out["unmatched_faces"] += 1

    def photo(pu):
        _remove(pu.photo_path)
        pu.photo_path = None
        return True
    for pu in p["photos"]:
        if step(photo, pu):
            out["punch_photos"] += 1

    out["skipped_on_hold"] = len({e.id for e in p["to_anon"] + p["to_purge"]} & held)
    for e in p["to_anon"]:
        if e.id in held:
            continue

        def anon(emp=e):
            counts = anonymise(db, emp)
            db.add(RetentionMark(employee_id=emp.id, kind="anonymised", counts=counts))
            return counts
        counts = step(anon)
        if counts is not None:
            out["anonymised"] += 1
            log_action(db, "employee_anonymised", None, {"counts": counts, "rule": "retention"},
                       resource_type="employee", resource_id=e.id)

    purge_ids = {e.id for e in p["to_purge"]}
    for e in p["to_purge"]:
        if e.id in held:
            continue

        def purge(emp=e):
            counts = purge_pay(db, emp, None, everything=True)
            db.add(RetentionMark(employee_id=emp.id, kind="pay_purged", counts=counts))
            return counts
        counts = step(purge)
        if counts is not None:
            out["pay_records_people"] += 1
            out["payslips"] += counts["payslips"]
            log_action(db, "pay_records_deleted", None, {"counts": counts, "rule": "retention"},
                       resource_type="employee", resource_id=e.id)
    # payslips past the limit of people still within it (left recently, but long-serving)
    pc = p["pay_cut"]
    for e in p["old_pay_people"]:
        if e.id in held or e.id in purge_ids:
            continue
        counts = step(purge_pay, db, e, (pc.year, pc.month), False)
        if counts:
            out["payslips"] += counts["payslips"]

    def trim():
        from app.services.audit_service import trim_audit
        return trim_audit(db, _at(p["audit_cut"]), [str(i) for i in held])
    out["audit_logs"] = step(trim) or 0

    def cctv_pictures():                              # 68: CCTV snapshots after their zone's days
        from app.services import cctv_alerts
        return cctv_alerts.purge_evidence(db)
    out["cctv_pictures"] = step(cctv_pictures) or 0

    def webhook_rows():                               # §66 phase 6: dead letters stay until handled
        from app.services import webhooks
        return webhooks.trim_old(db)
    out["webhook_deliveries"] = step(webhook_rows) or 0

    def payout_files():                               # Phase 7: bank files and responses after the pay records' years
        from app.services import payouts
        return payouts.purge_files(db, _at(p["pay_cut"]))
    out["payout_files"] = step(payout_files) or 0

    def privacy_requests():                           # §77: closed data requests after 7 years
        from app.services import privacy_requests as pr
        return pr.purge_closed(db, today)
    out["privacy_requests"] = step(privacy_requests) or 0

    def disclosure_answers():                         # §80 D7: disclosure answers after 7 years
        from app.services import disclosures
        return disclosures.purge_old(db, today, held)
    out["disclosure_answers"] = step(disclosure_answers) or 0

    if any(v for k, v in out.items() if k not in ("errors",)) or out["errors"]:
        log_action(db, "retention_run", None, {**out, "day": today.isoformat()}, resource_type="retention")
    return out
