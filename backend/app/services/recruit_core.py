"""
Roadmap 29: what every hiring part shares (vacancies, applicants, Meera, interviews, channels).

  settings_of(db)           the company-wide hiring settings (retention, Meera's name, referral wait …)
  next_number(...)          RQ-0001 / V-0001
  find_applicant(...)       the same person in this company (phone last 10 digits, or e-mail)
  upsert_applicant(...)     find or make an applicant; consent and retention are set here
  apply(...)                an application for a vacancy (one per person and vacancy)
  move(...)                 change an application's stage (a system line in the thread, audit)
  evaluate(...)             knock-out answers, the match score and the pay decision
  pay_decision / pay_text   the vacancy's band vs the expected pay; what Meera may say about pay
  add_message / tell        the conversation thread; a message to the candidate (WhatsApp / SMS)
  new_link / open_link      a link the candidate opens without a login
  set_retention / erase     when an applicant's data is deleted, and deleting it
  reason_codes / check_reason   §70: the coded reasons a rejection needs
  working_days_after(...)   §70: a due day in working days at a site (weekend days and holidays skipped)
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.langs import LANGS
from app.models.app_setting import AppSetting
from app.models.employee import Employee
from app.models.recruit import (OPEN_STAGES, REASON_DEFAULTS, STAGES, Applicant, ApplicantFile, Application,
                                RecruitLink, RecruitMessage, Vacancy)

log = logging.getLogger(__name__)

FILES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "applicants")

KEY = "recruit"
DEFAULTS = {
    "pool_months": 12,            # talent pool kept after the last activity
    "application_months": 6,      # a one-off application (no pool consent)
    "deletion_notice_hours": 48,
    "assistant_name": "Meera",
    "meera_knockout": False,      # §77: a failed knock-out goes to HR review (True: Meera ends screening); ADR 0015
    "consent_version": "2026-12",
    "referral_wait_days": 90,     # the referral bonus is due this long after joining
    "low_confidence": 0.5,        # a resume read below this goes to HR
    "chat_per_hour": 60,          # messages per web chat / phone an hour
    # §70: the manager's and the panel's steps
    "advert_approval": False,     # the hiring manager approves the advert before the job opens
    "shortlist_sla_days": 2,      # working days for the hiring manager's shortlist
    "booking_notice_hours": 1,    # a candidate books at least this long ahead
    "offer_reply_days": 3,        # working days to answer an offer
    "offer_attach_jd": True,      # the approved job description goes with the offer letter
    "panel_sees_pay": False,      # the panel sees the expected pay in the candidate pack
    "rating_sheet": None,         # {traits: [{key, label}], bands: [{label, min, max}]}; None: RATING_DEFAULT
    "reason_codes": None,         # [{code, label}]; None: REASON_DEFAULTS
    "internal_tell_manager": False,   # §77: an employee's internal application is told to their manager
    # §80 (D1-D4)
    "posting_channels": [],           # [{name, kind, run_days}]: HR's named channels (a newspaper, the intranet)
    "panel_confirm_days": 2,          # each panel member replies this many days before the interview (0: off)
    "candidate_confirm_days": 1,      # an unconfirmed candidate is reminded this many days before (0: off)
    "form_due_days": 1,               # the application form is due this many days after booking (0: off)
    "hire_question": "four_levels",   # the "would you hire?" answer: four_levels or yes_no (the SOP)
    "regret_signatory": None,         # {person_id, title, signature, signed_at}; None: the rejecting user or HR
}
# §80 D0: the client's SOP rating sheet (12 traits rated 1-5, total 60, five bands)
RATING_DEFAULT = {
    "traits": [{"key": k, "label": label} for k, label in (
        ("education", "Education / Technical Qualification"), ("knowledge", "Job Knowledge"),
        ("experience", "Work Experience"), ("communication", "Communication Skills"),
        ("interest", "Interest in Position and Organisation"), ("motivation", "Motivation to Succeed"),
        ("appearance", "Professional Appearance and Poise"), ("service", "Service Orientation"),
        ("insight", "Insight / Alertness"), ("job_fit", "Job Fit / Personality"),
        ("leadership", "Leadership / Supervisory Skills"), ("problem_solving", "Problem Solving / Initiative"))],
    "bands": [{"label": "Exceptional", "min": 48, "max": 60}, {"label": "Exceeds Expectations", "min": 39, "max": 47},
              {"label": "Meets Expectations", "min": 30, "max": 38}, {"label": "Below Expectations", "min": 21, "max": 29},
              {"label": "Job Fit Not Demonstrated", "min": 12, "max": 20}],
}
# §70's placeholder: sheets started on it keep its bands
RATING_2026_12 = {
    "traits": [{"key": k, "label": label} for k, label in (
        ("presentation", "Presentation and Manner"), ("communication", "Communication"),
        ("knowledge", "Job Knowledge"), ("experience", "Relevant Experience"), ("problem_solving", "Problem Solving"),
        ("planning", "Planning and Organisation"), ("teamwork", "Teamwork"), ("initiative", "Initiative"),
        ("integrity", "Integrity"), ("customer", "Customer Focus"), ("adaptability", "Adaptability"),
        ("motivation", "Motivation for the Role"))],
    "bands": [{"label": "Exceptional", "min": 48, "max": 60}, {"label": "Very Good", "min": 40, "max": 47},
              {"label": "Good", "min": 32, "max": 39}, {"label": "Fair", "min": 24, "max": 31},
              {"label": "Weak", "min": 12, "max": 23}],
}
HIRE_CHOICES = {"four_levels": ("strong_yes", "yes", "no", "strong_no"), "yes_no": ("yes", "no")}


def settings_of(db: Session) -> dict:
    row = db.get(AppSetting, KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}


def save_settings(db: Session, values: dict) -> dict:
    cur = settings_of(db)
    cur.update({k: v for k, v in values.items() if k in DEFAULTS})
    row = db.get(AppSetting, KEY)
    if row is None:
        db.add(AppSetting(key=KEY, value=json.dumps(cur)))
    else:
        row.value = json.dumps(cur)
    db.flush()
    return cur


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def next_number(db: Session, model, prefix: str, column: str = "number") -> str:
    col = getattr(model, column)
    last = db.query(col).filter(col.like(f"{prefix}-%")).execution_options(skip_scope=True).order_by(
        func.length(col).desc(), col.desc()).first()
    n = int(last[0].split("-")[-1]) + 1 if last and last[0].split("-")[-1].isdigit() else 1
    return f"{prefix}-{n:04d}"


# ─────────────────────────────────────────────── people

def digits(s: str | None) -> str:
    return "".join(ch for ch in (s or "") if ch.isdigit())


def check_contact(phone: str | None, email: str | None) -> tuple[str | None, str | None]:
    """A typed phone and e-mail, cleaned; a 422 on the field when the format is wrong."""
    from app.schemas.employee import _validate_email, _validate_phone
    out = []
    for field, v, check in (("phone", phone, _validate_phone), ("email", email, _validate_email)):
        try:
            out.append(check(v))
        except ValueError as e:
            raise HTTPException(422, [{"loc": ["body", field], "msg": str(e), "type": "value_error"}])
    return out[0], out[1]


def find_applicant(db: Session, entity_id: int, phone: str | None, email: str | None) -> Applicant | None:
    tail = digits(phone)[-10:]
    mail = (email or "").strip().lower()
    conds = []
    if len(tail) >= 7:
        conds.append(Applicant.phone.like(f"%{tail[-7:]}"))
    if mail:
        conds.append(func.lower(Applicant.email) == mail)
    if not conds:
        return None
    for a in (db.query(Applicant).filter(Applicant.entity_id == entity_id, Applicant.erased_at.is_(None), or_(*conds))
              .order_by(Applicant.id).limit(20)):
        if (len(tail) >= 7 and digits(a.phone)[-10:] == tail) or (mail and (a.email or "").lower() == mail):
            return a
    return None


def former_employee(db: Session, phone: str | None, email: str | None) -> Employee | None:
    from app.services.candidates import duplicates
    d = duplicates(db, phone, email)
    return db.get(Employee, d["former"][0]["id"]) if d["former"] else None


def current_employee(db: Session, phone: str | None, email: str | None) -> Employee | None:
    from app.services.candidates import duplicates
    d = duplicates(db, phone, email)
    return db.get(Employee, d["employees"][0]["id"]) if d["employees"] else None


PROFILE_FIELDS = ("city", "experience_years", "current_employer", "current_pay", "expected_pay", "notice_days",
                  "skills", "education", "employers", "certifications", "languages")


def upsert_applicant(db: Session, entity_id: int, *, name: str, phone: str | None = None, email: str | None = None,
                     language: str = "en", source: str = "careers", source_detail: str | None = None,
                     consent: bool = False, pool_consent: bool | None = None, agency_id: int | None = None,
                     referrer_id: int | None = None, by: int | None = None, match_email: bool = True,
                     trusted: bool = True, **profile) -> tuple[Applicant, bool]:
    """The same person (phone / e-mail) is reused; new facts fill blanks, never overwrite what HR checked.
    match_email=False: reuse only on the phone. trusted=False: an existing record's details are left alone."""
    if not phone and not email:
        raise HTTPException(422, [{"loc": ["body", "phone"], "msg": "A phone number or an e-mail, please",
                                   "type": "value_error"}])
    a = find_applicant(db, entity_id, phone, email if match_email else None)
    made = a is None
    now = datetime.utcnow()
    if made:
        a = Applicant(entity_id=entity_id, name=(name or "").strip()[:120] or "Unknown", phone=phone,
                      email=(email or "").strip().lower() or None, language=language if language in LANGS
                      else "en", source=source, source_detail=source_detail, agency_id=agency_id,
                      referrer_id=referrer_id, created_by=by)
        fe = former_employee(db, phone, email)
        a.former_employee_id = fe.id if fe else None
        db.add(a)
    elif trusted:
        a.phone = a.phone or phone
        a.email = a.email or ((email or "").strip().lower() or None)
    for k, v in profile.items():
        if k in PROFILE_FIELDS and v not in (None, "", []) and (made or a.parse_status != "checked" or
                                                                getattr(a, k) in (None, "", [])) and (made or trusted):
            setattr(a, k, v)
    if consent and (made or trusted):
        a.consent_at = now
        a.consent_version = settings_of(db)["consent_version"]
    if pool_consent is not None and (made or trusted):
        a.pool_consent = bool(pool_consent)
        a.pool_consent_at = now
    a.last_activity_at = now
    db.flush()
    set_retention(db, a)
    return a, made


def apply(db: Session, a: Applicant, v: Vacancy, *, source: str | None = None, answers: dict | None = None,
          channel_post_id: int | None = None, expected_pay: float | None = None,
          by: int | None = None, update: bool = True) -> tuple[Application, bool]:
    if v.entity_id != a.entity_id:
        raise HTTPException(422, "This job belongs to another company")
    app = db.query(Application).filter(Application.applicant_id == a.id, Application.vacancy_id == v.id).first()
    if app is not None:
        if not update:
            return app, False
        if answers:
            app.answers = {**(app.answers or {}), **answers}
        if expected_pay:
            app.expected_pay = expected_pay
        return app, False
    app = Application(applicant_id=a.id, vacancy_id=v.id, entity_id=v.entity_id, source=source or a.source,
                      answers=answers or {}, channel_post_id=channel_post_id,
                      expected_pay=expected_pay or a.expected_pay, owner_id=v.recruiter_id)
    from app.services import recruit_campaigns                     # §78 K: the running campaign it counts for
    app.campaign_id = recruit_campaigns.campaign_of(db, v)
    db.add(app)
    db.flush()
    add_message(db, a, f"Applied for {v.title} ({v.code})", "system", application=app)
    from app.services.audit_service import log_action
    log_action(db, "application_made", performed_by=by, resource_type="application", resource_id=app.id,
               details={"vacancy": v.code, "source": app.source})
    a.last_activity_at = datetime.utcnow()
    set_retention(db, a)
    return app, True


def reason_codes(db: Session) -> list[dict]:
    """§70: the company's coded reasons (labels HR may rename; the codes stay)."""
    return settings_of(db)["reason_codes"] or [dict(r) for r in REASON_DEFAULTS]


def rating_sheet(db: Session) -> dict:
    """§70: the joint rating sheet's traits and bands."""
    return settings_of(db)["rating_sheet"] or RATING_DEFAULT


def sheet_bands(db: Session, traits: list[dict] | None) -> list[dict]:
    """§80 D0: the bands for a sheet; one started on §70's placeholder (no company list) keeps the placeholder's."""
    saved = settings_of(db)["rating_sheet"]
    if saved is None and [t.get("key") for t in traits or []] == [t["key"] for t in RATING_2026_12["traits"]]:
        return RATING_2026_12["bands"]
    return (saved or RATING_DEFAULT)["bands"]


def hire_choices(db: Session) -> tuple[str, ...]:
    """§80 D3: the answers to "would you hire?" (yes / no, or the four levels)."""
    return HIRE_CHOICES.get(settings_of(db)["hire_question"], HIRE_CHOICES["four_levels"])


def posting_channels(db: Session) -> list[dict]:
    """§80 D1: HR's named channels."""
    return [dict(c) for c in settings_of(db)["posting_channels"] or []]


def clean_posting_channels(raw) -> list[dict]:
    """§80 D1: up to 30 named channels, each name once, a kind and a default run (1-365 days, 7 if not given)."""
    from app.models.recruit import CHANNEL_KINDS
    if not isinstance(raw, list) or len(raw) > 30:
        raise _field_err("posting_channels", "Up to 30 channels")
    out, seen = [], set()
    for i, c in enumerate(raw):
        c = c if isinstance(c, dict) else {}
        name = " ".join(str(c.get("name") or "").split())[:80]
        if len(name) < 2:
            raise _field_err(f"posting_channels.{i}.name", "Name the channel")
        if name.lower() in seen:
            raise _field_err(f"posting_channels.{i}.name", "Each channel once")
        seen.add(name.lower())
        kind = c.get("kind") or "other"
        if kind not in CHANNEL_KINDS:
            raise _field_err(f"posting_channels.{i}.kind", ", ".join(CHANNEL_KINDS))
        try:
            days = 7 if c.get("run_days") in (None, "") else int(c["run_days"])
        except (TypeError, ValueError):
            days = 0
        if not 1 <= days <= 365:
            raise _field_err(f"posting_channels.{i}.run_days", "1 to 365 days")
        out.append({"name": name, "kind": kind, "run_days": days})
    return out


def clean_regret_signatory(db: Session, raw) -> dict | None:
    """§80 D4: someone in HR who signs regret letters, with the title printed under their name; their signature
    stays only while they stay the signatory."""
    if raw is None or not (raw or {}).get("person_id"):
        return None
    try:
        pid = int(raw["person_id"])
    except (TypeError, ValueError):
        raise _field_err("regret_signatory.person_id", "Choose a person") from None
    p = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == pid).first()
    if p is None or not p.is_active or p.role != "admin":
        raise _field_err("regret_signatory.person_id", "Choose an active person in HR")
    title = " ".join(str(raw.get("title") or p.designation or "").split())[:100]
    if len(title) < 2:
        raise _field_err("regret_signatory.title", "Their title, as printed on the letter")
    cur = settings_of(db)["regret_signatory"] or {}
    keep = cur.get("person_id") == pid
    return {"person_id": pid, "title": title, "signature": cur.get("signature") if keep else None,
            "signed_at": cur.get("signed_at") if keep else None}


def _field_err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", *field.split(".")], "msg": msg, "type": "value_error"}])


def _slug(text: str, used: set) -> str:
    import re
    base = re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")[:24] or "item"
    out, n = base, 2
    while out in used:
        out, n = f"{base}_{n}", n + 1
    used.add(out)
    return out


def clean_rating_sheet(raw) -> dict:
    """§70: 1-20 traits rated 1-5; bands cover every total from the lowest to the highest, no gap or overlap."""
    if not isinstance(raw, dict):
        raise _field_err("rating_sheet", "Traits and bands")
    traits, used, labels = [], set(), set()
    for i, t in enumerate(raw.get("traits") or []):
        label = " ".join(str((t or {}).get("label") or "").split())[:80]
        if len(label) < 2:
            raise _field_err(f"rating_sheet.traits.{i}", "Name each trait")
        if label.lower() in labels:
            raise _field_err(f"rating_sheet.traits.{i}", "Each trait once")
        labels.add(label.lower())
        key = str((t or {}).get("key") or "").strip()[:24]
        key = key if key and key not in used else _slug(label, used)
        used.add(key)
        traits.append({"key": key, "label": label})
    if not 1 <= len(traits) <= 20:
        raise _field_err("rating_sheet.traits", "1 to 20 traits")
    lo, hi = len(traits), 5 * len(traits)
    bands = []
    for i, b in enumerate(raw.get("bands") or []):
        try:
            bmin, bmax = int((b or {}).get("min")), int((b or {}).get("max"))
        except (TypeError, ValueError):
            raise _field_err(f"rating_sheet.bands.{i}", "A lowest and a highest total") from None
        label = " ".join(str((b or {}).get("label") or "").split())[:40]
        if not label or bmin > bmax:
            raise _field_err(f"rating_sheet.bands.{i}", "A name, and the lowest total not above the highest")
        bands.append({"label": label, "min": bmin, "max": bmax})
    if not 1 <= len(bands) <= 10:
        raise _field_err("rating_sheet.bands", "1 to 10 bands")
    cover = sorted(bands, key=lambda b: b["min"])
    ok = cover[0]["min"] == lo and cover[-1]["max"] == hi and all(
        x["max"] + 1 == y["min"] for x, y in zip(cover, cover[1:]))
    if not ok:
        raise _field_err("rating_sheet.bands", f"Bands from {lo} to {hi} with no gap or overlap")
    return {"traits": traits, "bands": sorted(bands, key=lambda b: -b["min"])}


def clean_reason_codes(db: Session, raw) -> list[dict]:
    """§70: HR renames or adds reasons; a reason the system uses, or one already given, stays."""
    from app.models.recruit import SYSTEM_REASONS, ShortlistRequest
    if not isinstance(raw, list):
        raise _field_err("reason_codes", "A list of reasons")
    out, used = [], set()
    for i, r in enumerate(raw):
        label = " ".join(str((r or {}).get("label") or "").split())[:60]
        if len(label) < 2:
            raise _field_err(f"reason_codes.{i}", "Name each reason")
        code = str((r or {}).get("code") or "").strip()[:30]
        code = code if code and code not in used else _slug(label, used)
        used.add(code)
        out.append({"code": code, "label": label})
    gone = {r["code"] for r in reason_codes(db)} - used
    keep = gone & set(SYSTEM_REASONS)
    in_use = {c for (c,) in db.query(Application.reason_code).filter(Application.reason_code.in_(gone or [""]))
              .distinct()} | {c for (c,) in db.query(ShortlistRequest.reason_code)
                              .filter(ShortlistRequest.reason_code.in_(gone or [""])).distinct()}
    if keep | in_use:
        raise _field_err("reason_codes", f"These reasons are in use and stay: {', '.join(sorted(keep | in_use))}")
    return out


def working_days_after(db: Session, entity_id: int | None, location_id: int | None, start: date, n: int) -> date:
    """§70: the day n working days after `start` (the company's weekend days and the site's holidays skipped)."""
    from app.services.attendance_status import is_off_day
    d, left = start, max(0, int(n))
    for _ in range(left + 60):
        if left <= 0:
            break
        d += timedelta(days=1)
        if not is_off_day(db, d, entity_id, location_id):
            left -= 1
    return d


def check_reason(db: Session, code: str | None, reason: str | None = None) -> str:
    """§70: a rejection needs a known code; "other" needs the words too."""
    codes = {r["code"] for r in reason_codes(db)}
    if not code or code not in codes:
        raise HTTPException(422, [{"loc": ["body", "reason_code"], "msg": "Choose a reason", "type": "value_error"}])
    if code == "other" and not (reason or "").strip():
        raise HTTPException(422, [{"loc": ["body", "reason"], "msg": "Write why", "type": "value_error"}])
    return code


def close_requests(db: Session, app: Application, decision: str = "hr", by: int | None = None) -> int:
    """§70: an open shortlist request ends when the application moves on without the manager's decision."""
    from app.models.recruit import ShortlistRequest
    rows = (db.query(ShortlistRequest).execution_options(skip_scope=True)
            .filter(ShortlistRequest.application_id == app.id, ShortlistRequest.decision.is_(None)).all())
    for r in rows:
        r.decision, r.decided_by, r.decided_at = decision, by, datetime.utcnow()
    return len(rows)


def move(db: Session, app: Application, stage: str, *, by: int | None = None, reason: str | None = None,
         reason_code: str | None = None) -> Application:
    if stage not in STAGES:
        raise HTTPException(422, f"Unknown stage: {stage}")
    if app.stage == stage:
        return app
    if app.stage in ("selected", "rejected", "withdrawn") and by is None:
        return app                                      # a closed application is reopened only by a person
    if stage == "rejected":
        app.reason_code = check_reason(db, reason_code, reason)
    elif app.stage == "rejected":
        app.reason_code = None
    close_requests(db, app, "hr", by)
    old, app.stage, app.stage_at = app.stage, stage, datetime.utcnow()
    if stage in ("rejected", "withdrawn") and reason:
        app.outcome_reason = reason[:300]
    line = f"Stage: {old} → {stage}" + (f" ({reason})" if reason else "")
    add_message(db, app.applicant, line, "system", application=app, hr_id=by)
    from app.services.audit_service import log_action
    log_action(db, "application_stage", performed_by=by, resource_type="application", resource_id=app.id,
               details={"from": old, "to": stage, "reason": reason, "reason_code": app.reason_code
                        if stage == "rejected" else None})
    try:
        from app.services import webhooks
        if "application.stage" in getattr(webhooks, "EVENTS", ()):
            webhooks.emit(db, "application.stage", {"id": app.id, "from": old, "to": stage})
    except Exception:  # noqa: BLE001
        log.warning("recruit: webhook failed", exc_info=True)
    return app


# ─────────────────────────────────────────────── screening

def _answer_ok(rule: dict, answer) -> bool:
    op, want = rule.get("op", "eq"), rule.get("value")
    if answer is None or answer == "":
        return False
    try:
        if op == "eq":
            return str(answer).strip().lower() == str(want).strip().lower()
        if op == "gte":
            return float(answer) >= float(want)
        if op == "lte":
            return float(answer) <= float(want)
        if op == "in":
            return str(answer).strip().lower() in [str(x).strip().lower() for x in (want or [])]
    except (TypeError, ValueError):
        return False
    return True


def pay_decision(v: Vacancy, expected: float | None) -> str | None:
    """ok (≤ target), discuss (target < pay ≤ max), above (> max); None: unknown pay or no band."""
    if not expected or not (v.pay_target or v.pay_max):
        return None
    target = v.pay_target or v.pay_max
    if expected <= target:
        return "ok"
    if v.pay_max and expected <= v.pay_max:
        return "discuss"
    return "above"


def money(n: float | None, currency: str) -> str:
    if n is None:
        return ""
    sym = {"INR": "₹", "AED": "AED ", "SAR": "SAR ", "USD": "$"}.get(currency, currency + " ")
    return f"{sym}{n:,.0f}"


def pay_text(v: Vacancy, lang: str = "en") -> str | None:
    """What the careers page and Meera may say about pay (admin's choice), or None."""
    from app.services.recruit_texts import t
    per = t(lang, f"per_{v.pay_basis}") if v.pay_basis in ("monthly", "daily", "ctc_year") else ""
    if v.pay_disclosure == "up_to" and (v.pay_max or v.pay_target):
        return t(lang, "pay_up_to", amount=money(v.pay_max or v.pay_target, v.currency), per=per)
    if v.pay_disclosure == "range" and v.pay_min and (v.pay_max or v.pay_target):
        return t(lang, "pay_range", low=money(v.pay_min, v.currency), high=money(v.pay_max or v.pay_target, v.currency),
                 per=per)
    return None


def _skill_hits(a: Applicant, skill: dict) -> bool:
    words = [skill.get("name", "")] + list(skill.get("keywords") or [])
    hay = " ".join([" ".join(map(str, a.skills or [])), " ".join(map(str, a.certifications or [])),
                    a.resume_text or ""]).lower()
    return any(w and w.strip().lower() in hay for w in words)


def evaluate(db: Session, app: Application) -> dict:
    """Knock-outs from the answers, a 0-100 match score, the pay decision; sets the application's fields."""
    v, a = app.vacancy, app.applicant
    answers = app.answers or {}
    questions = v.questions or []
    knock, missing = None, []
    for q in questions:
        qid = q.get("id")
        if qid not in answers:
            if q.get("required") or q.get("knockout"):
                missing.append(qid)
            continue
        if q.get("knockout") and not _answer_ok(q["knockout"], answers[qid]):
            knock = knock or qid
    parts, total = [], 0.0
    for s in v.skills or []:
        w = float(s.get("weight") or 1)
        hit = _skill_hits(a, s)
        parts.append({"skill": s.get("name"), "weight": w, "hit": hit})
        total += w
    got = sum(p["weight"] for p in parts if p["hit"])
    exp_ok = None
    if v.experience_min:
        exp_ok = (a.experience_years or 0) >= v.experience_min
        total += 2
        got += 2 if exp_ok else 0
    score = round(100 * got / total) if total else None
    pay = pay_decision(v, app.expected_pay or a.expected_pay)
    notice = (v.notice_max_days is not None and a.notice_days is not None and a.notice_days > v.notice_max_days)
    low = a.parse_status == "parsed" and (a.parse_confidence or 1) < settings_of(db)["low_confidence"]
    hr = None
    if pay == "discuss":
        hr = "out_of_band"
    elif pay == "above":
        hr = "above_band"
    elif notice:
        hr = "notice"
    elif low:
        hr = "low_confidence"
    app.score = score
    app.score_detail = {"skills": parts, "experience_ok": exp_ok, "pay": pay, "notice_over": notice,
                        "missing": missing}
    if knock:
        app.knockout_failed = knock
        app.screening = "failed"
    elif missing:
        app.screening = "asking"
    elif hr:
        app.screening, app.hr_reason = "needs_hr", hr
    else:
        app.screening = "passed"
    return {"knockout": knock, "missing": missing, "score": score, "pay": pay, "hr_reason": hr,
            "screening": app.screening}


# ─────────────────────────────────────────────── conversation

def add_message(db: Session, a: Applicant | None, body: str, author: str, *, channel: str = "web",
                application: Application | None = None, hr_id: int | None = None, meta: dict | None = None,
                session=None, entity_id: int | None = None) -> RecruitMessage:
    m = RecruitMessage(applicant_id=a.id if a else None, application_id=application.id if application else None,
                       session_id=session.id if session else None,
                       entity_id=entity_id or (a.entity_id if a else session.entity_id),
                       channel="note" if author == "system" else channel, author=author, hr_id=hr_id,
                       body=(body or "")[:8000], meta=meta)
    db.add(m)
    if application is not None and author in ("candidate", "meera", "hr"):
        application.last_message_at = datetime.utcnow()
    db.flush()
    return m


def country_of(db: Session, entity_id: int) -> str | None:
    from app.models.org import LegalEntity
    e = db.get(LegalEntity, entity_id)
    return e.country if e else None


def tell(db: Session, a: Applicant, text: str, *, application: Application | None = None, hr_id: int | None = None,
         author: str = "hr", channel: str | None = None, attachments: list | None = None,
         subject: str | None = None) -> RecruitMessage:
    """A message to the candidate: WhatsApp / SMS (the HR message template), else e-mail (§66), kept in the thread
    with meta.delivery for an e-mail: test / sent / failed, or no_contact."""
    delivery = None
    if channel != "web":
        from app.services import messaging
        if a.phone:
            messaging.notify_phone(db, a.phone, country_of(db, a.entity_id), "hr_message", lang=a.language,
                                   name=(a.name or "").split(" ")[0], message=text)
        elif a.email:
            from app.models.org import LegalEntity
            from app.services.recruit_texts import t
            ent = db.get(LegalEntity, a.entity_id) if a.entity_id else None
            subject = subject or t(a.language or "en", "email_subject", company=ent.name if ent else "HR")
            delivery = messaging.notify_email(db, a.email, "hr_message", subject, text, lang=a.language or "en",
                                              attachments=attachments).status
        else:
            delivery = "no_contact"
    meta = {"delivery": delivery} if delivery else {}
    if attachments and not a.phone and a.email:
        meta["attachments"] = [x[0] for x in attachments]
    return add_message(db, a, text, author, channel=channel or ("whatsapp" if a.phone else "email"),
                       application=application, hr_id=hr_id, meta=meta or None)


# ─────────────────────────────────────────────── links

def new_link(db: Session, a: Applicant, purpose: str, *, application: Application | None = None,
             days: int = 14) -> str:
    raw = secrets.token_urlsafe(24)
    db.add(RecruitLink(applicant_id=a.id, application_id=application.id if application else None, purpose=purpose,
                       token_sha256=sha(raw), expires_at=datetime.utcnow() + timedelta(days=days)))
    db.flush()
    return raw


def open_link(db: Session, raw: str, purpose: str) -> RecruitLink:
    if not raw or len(raw) > 100:
        raise HTTPException(404, "This link is not valid. Check that you opened the whole link from the message.")
    l = (db.query(RecruitLink).filter(RecruitLink.token_sha256 == sha(raw), RecruitLink.purpose == purpose)
         .execution_options(skip_scope=True).first())
    if l is None:
        raise HTTPException(404, "This link is not valid. Check that you opened the whole link from the message.")
    if l.expires_at < datetime.utcnow():
        raise HTTPException(410, "This link has expired. Ask us for a new one on WhatsApp or on the careers page.")
    return l


LAST_BASE: dict = {"url": ""}


def remember_base(origin: str | None) -> None:
    """With no PUBLIC_APP_URL, links use the app address the browser last used (a checked origin).
    2026-12-08 sweep: only an origin CORS allows (core/config.trusted_origin), never any site's."""
    from app.core.config import trusted_origin
    from app.services.password_links import ORIGIN_RE
    o = trusted_origin(origin)
    if o and ORIGIN_RE.match(o):
        LAST_BASE["url"] = o


def public_url(path: str) -> str:
    from app.core.config import settings
    base = (getattr(settings, "PUBLIC_APP_URL", "") or "").rstrip("/") or LAST_BASE["url"]
    return f"{base}{path}"


def _staff_token(headers: dict) -> bool:
    """A valid staff sign-in token on the call (checked: signature and expiry; nothing else)."""
    auth = (headers.get(b"authorization") or b"").decode("latin-1")
    if not auth.lower().startswith("bearer "):
        return False
    from app.core.security import decode_token
    try:
        return bool(decode_token(auth[7:].strip()).get("sub"))
    except Exception:  # noqa: BLE001  not a valid token
        return False


class RememberBase:
    """ASGI middleware: notes the browser's origin on HR's hiring calls when PUBLIC_APP_URL is empty.
    2026-12-08 sweep: signed-in calls only (a candidate's public call can't move the links)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and str(scope.get("path", "")).startswith("/api/recruit"):
            from app.core.config import settings
            if not (settings.PUBLIC_APP_URL or "").strip():
                h = dict(scope.get("headers") or [])
                if _staff_token(h):
                    remember_base((h.get(b"origin") or b"").decode("latin-1")
                                  or (h.get(b"referer") or b"").decode("latin-1"))
        await self.app(scope, receive, send)


# ─────────────────────────────────────────────── retention (DPDP / PDPL)

def set_retention(db: Session, a: Applicant) -> None:
    s = settings_of(db)
    months = s["pool_months"] if a.pool_consent else s["application_months"]
    open_ = db.query(Application.id).filter(Application.applicant_id == a.id,
                                            Application.stage.in_(OPEN_STAGES)).first() if a.id else None
    if open_:
        a.delete_after = None                           # kept while an application is open
        return
    base = (a.last_activity_at or datetime.utcnow()).date()
    a.delete_after = base + timedelta(days=round(months * 30.4))
    a.deletion_notice_at = None


def erase(db: Session, a: Applicant, *, by: int | None = None, why: str = "retention") -> None:
    """Delete the person's data; the row stays as an empty shell so reports still count it."""
    for f in list(a.files):
        try:
            if f.path and os.path.exists(f.path):
                os.remove(f.path)
        except OSError:
            log.warning("recruit: could not delete a file", exc_info=True)
        db.delete(f)
    for m in db.query(RecruitMessage).filter(RecruitMessage.applicant_id == a.id):
        m.body, m.meta = "(deleted)", None
    a.name, a.phone, a.email = "Deleted applicant", None, None
    for k in ("city", "current_employer", "resume_text", "parsed", "embedding", "notes", "source_detail"):
        setattr(a, k, None)
    for k in ("skills", "education", "employers", "certifications", "languages", "tags"):
        setattr(a, k, [])
    a.current_pay = a.expected_pay = a.experience_years = a.notice_days = None
    a.pool_consent, a.erased_at, a.delete_after = False, datetime.utcnow(), None
    from app.models.recruit import Interview, PanelSheet, ShortlistRequest
    for app in a.applications:
        app.answers, app.summary = {}, None
        app.form = app.prescreen = None                                      # §70
        for r in db.query(ShortlistRequest).execution_options(skip_scope=True).filter(
                ShortlistRequest.application_id == app.id):
            r.note = r.decision_note = None
            if r.decision is None:
                r.decision, r.decided_by, r.decided_at = "closed", by, datetime.utcnow()
        for sh in (db.query(PanelSheet).execution_options(skip_scope=True).join(Interview, Interview.id == PanelSheet.interview_id)
                   .filter(Interview.application_id == app.id)):
            sh.comments = None
            sh.ratings = [{**x, "note": None} for x in sh.ratings or []]
        if app.stage in OPEN_STAGES:
            app.stage, app.outcome_reason = "withdrawn", "data deleted"
    from app.services.audit_service import log_action
    log_action(db, "applicant_erased", performed_by=by, resource_type="applicant", resource_id=a.id,
               details={"why": why})


def due_for_deletion(db: Session, today: date | None = None) -> list[Applicant]:
    today = today or date.today()
    return (db.query(Applicant).filter(Applicant.erased_at.is_(None), Applicant.delete_after.isnot(None),
                                       Applicant.delete_after <= today).all())


def files_of(a: Applicant, kind: str = "resume") -> list[ApplicantFile]:
    return sorted([f for f in a.files if f.kind == kind], key=lambda f: f.id, reverse=True)
