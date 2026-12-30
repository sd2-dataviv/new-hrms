"""
Phase 11 B: candidates, offers and the links candidates open without a login.

  duplicates(db, phone, email)      open candidates, employees and people who left with the same phone / email
  make_offer / send_offer           the letter from the offer-letter template, sent as a link
  link(db, token, purpose)          the link behind a token (404 / 410 in plain words)
  send_otp / verify_otp             a 6-digit code to the candidate's phone; a short session after it
  accept / decline                  typed full name + OTP session; the signed PDF has an audit page
  expire_offers(db)                 sent offers past their date become "expired"
  drop / offer_next                 §70: a dropped joiner; after a decline or a lapse, the vacancy's next ranked choice
"""
from __future__ import annotations

import hashlib
import hmac
import html as html_lib
import os
import re
import secrets
import time
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.candidate import OPEN_STATUSES, Candidate, CandidateLink, Offer
from app.models.employee import Employee
from app.services import org_scope

OTP_TTL = timedelta(minutes=10)
OTP_GAP = 60                       # seconds between two codes
OTP_PER_HOUR = 5
MAX_FAILS = 5
LOCK = timedelta(minutes=15)
SESSION_TTL = 2 * 3600
LETTER_SESSION_TTL = 15 * 60          # 28 O: an offer link's session is short (view-only)
OFFERS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "offers")
DAYS_PER_MONTH, HOURS_PER_MONTH = 26, 208


def sha(text: str | bytes) -> str:
    return hashlib.sha256(text.encode() if isinstance(text, str) else text).hexdigest()


# ─────────────────────────────────────────────────────────────── people

def entity_of(db: Session, c: Candidate):
    from app.services import org_scope
    return org_scope.entity_of_location(db, c.location)


def pays_hra(db: Session, c: Candidate) -> bool:
    """The joiner's company is Indian: its payroll adds 40 % HRA to a monthly basic (pay_parts / pay_text)."""
    from app.services import india_compliance
    return india_compliance.is_indian(entity_of(db, c))


def phone_e164(db: Session, location_id: int, phone: str) -> str:
    from app.models.location import Location
    from app.services import messaging, org_scope
    loc = db.get(Location, location_id)
    ent = org_scope.entity_of_location(db, loc)
    out = messaging.e164(phone, ent.country if ent else None)
    if not out:
        raise HTTPException(422, [{"loc": ["body", "phone"], "msg": "A mobile number with its country code, e.g. +91 98765 43210",
                                   "type": "value_error"}])
    return out


def _digits(s: str | None) -> str:
    return "".join(ch for ch in (s or "") if ch.isdigit())


def _bare(col):
    """The phone column without spaces, dashes, dots or brackets (works on Postgres and SQLite)."""
    for ch in (" ", "-", ".", "(", ")"):
        col = func.replace(col, ch, "")
    return col


def duplicates(db: Session, phone: str | None, email: str | None, exclude_id: int | None = None,
               same_person_id: int | None = None) -> dict:
    """Same phone (last 10 digits) or email: open candidates, active employees, people who left."""
    tail = _digits(phone)[-10:]
    mail = (email or "").strip().lower()
    out = {"candidates": [], "employees": [], "former": []}
    if len(tail) < 7 and not mail:
        return out
    conds = []
    if len(tail) >= 7:
        conds.append(_bare(Candidate.phone).like(f"%{tail[-7:]}%"))
    if mail:
        conds.append(func.lower(Candidate.email) == mail)
    for c in db.query(Candidate).filter(or_(*conds), Candidate.status.in_(OPEN_STATUSES)).limit(20):
        if c.id != exclude_id and (_digits(c.phone)[-10:] == tail or (mail and (c.email or "").lower() == mail)):
            out["candidates"].append({"id": c.id, "name": c.name, "status": c.status, "designation": c.designation})
    econds = []
    if len(tail) >= 7:
        econds.append(_bare(Employee.phone).like(f"%{tail[-7:]}%"))
    if mail:
        econds.append(func.lower(Employee.email) == mail)
    for e in db.query(Employee).filter(or_(*econds)).limit(20):
        if e.id == same_person_id:                       # rejoin_of_id: the same person (e.g. an intern offered a job)
            continue
        if _digits(e.phone)[-10:] == tail or (mail and (e.email or "").lower() == mail):
            row = {"id": e.id, "name": e.name, "employee_code": e.employee_code, "designation": e.designation,
                   "left_on": None}
            (out["employees"] if e.is_active else out["former"]).append(row)
    return out


def view(c: Candidate, with_offers: bool = True) -> dict:
    from app.routers.employees import record_version
    out = {"id": c.id, "name": c.name, "phone": c.phone, "email": c.email, "location_id": c.location_id,
           "location": c.location.name if c.location else None, "department": c.department,
           "designation": c.designation, "reporting_manager": ({"id": c.manager.id, "name": c.manager.name}
                                                                if c.manager else None),
           "shift_id": c.shift_id, "line_id": c.line_id, "employment_type": c.employment_type,
           "grade_id": c.grade_id,                                # Phase 5
           "pay_basis": c.pay_basis, "monthly_salary": c.monthly_salary, "pay_rate": c.pay_rate,
           "salary_structure_id": c.salary_structure_id, "ctc_annual": c.ctc_annual,
           "joining_date": c.joining_date.isoformat() if c.joining_date else None, "source": c.source,
           "referred_by": {"id": c.referred_by.id, "name": c.referred_by.name} if c.referred_by else None,
           "agency_id": c.agency_id, "rejoin_of_id": c.rejoin_of_id, "language": c.language, "status": c.status,
           "internship_track": c.internship_track,
           "internship_end": c.internship_end.isoformat() if c.internship_end else None,
           "mentor": {"id": c.mentor.id, "name": c.mentor.name} if c.mentor else None, "college": c.college,
           "converting": is_conversion(c),
           "drop_reason": c.drop_reason, "notes": c.notes, "employee_id": c.employee_id,
           "created_at": c.created_at.isoformat() if c.created_at else None}
    if c.status in ("declined", "expired"):                     # §70: Offer to the Next Candidate
        from sqlalchemy.orm import object_session
        s = object_session(c)
        out["next_choice"] = next_choice(s, c) if s is not None else None
        out["from_vacancy"] = s is not None and application_of(s, c) is not None
    if with_offers:
        out["offers"] = [offer_view(o) for o in c.offers if (o.kind or "offer") == "offer"]
        cur = current_offer(c)
        out["offer"] = offer_view(cur) if cur else None
    out["version"] = record_version({k: v for k, v in out.items() if k not in ("offers", "offer")})
    return out


def current_offer(c: Candidate) -> Offer | None:
    rows = [o for o in c.offers if (o.kind or "offer") == "offer"]
    return rows[-1] if rows else None


def offer_view(o: Offer) -> dict:
    sig = o.signature or {}
    return {"id": o.id, "kind": o.kind or "offer", "version": o.version, "status": o.status, "terms": o.terms or {},
            "note": o.note, "countersigned": bool((o.signature or {}).get("countersigned_by")),
            "countersigned_name": (o.signature or {}).get("countersigned_name"),
            "countersigned_at": (o.signature or {}).get("countersigned_at"),
            "created_at": o.created_at.isoformat() if o.created_at else None,
            "expires_at": o.expires_at.isoformat() if o.expires_at else None,
            "sent_at": o.sent_at.isoformat() if o.sent_at else None,
            "decided_at": o.decided_at.isoformat() if o.decided_at else None, "decline_reason": o.decline_reason,
            "signed_name": sig.get("name"), "signed_pdf": bool(o.pdf_file), "pdf_sha256": o.pdf_sha256,
            "html_sha256": o.html_sha256, "ref_no": ref_of(o),
            "signatory": (o.terms or {}).get("signatory"), "sign": (o.terms or {}).get("sign")}


def candidate_view(o: Offer) -> dict:
    """The same for the candidate's link, without the company's own notes (who asked, a background check override,
    pay above the band)."""
    out = {k: v for k, v in offer_view(o).items() if k not in ("sign", "signatory")}
    out["terms"] = {k: v for k, v in (o.terms or {}).items()
                    if k not in ("sign", "signatory", "link_sent", "above_band")}
    return out


# ─────────────────────────────────────────────────────────────── the offer letter

def _money(v) -> str:
    return f"{float(v or 0):,.0f}"


def terms_of(db: Session, c: Candidate) -> dict:
    ent = entity_of(db, c)
    cur = (ent.currency if ent else "INR").upper()
    return {"designation": c.designation, "department": c.department, "location": c.location.name if c.location else None,
            "employment_type": c.employment_type, "pay_basis": c.pay_basis, "monthly_salary": c.monthly_salary,
            "pay_rate": c.pay_rate, "currency": cur, "joining_date": c.joining_date.isoformat(),
            **({"salary_structure_id": c.salary_structure_id, "ctc_annual": c.ctc_annual}
               if c.salary_structure_id else {}),
            "company": org_scope.letterhead(ent)["name"],
            **({"internship_track": c.internship_track or "intern",
                "internship_end": c.internship_end.isoformat() if c.internship_end else None,
                "mentor": c.mentor.name if c.mentor else None,
                "college": (c.college or {}).get("name")} if (c.employment_type or "") == "intern" else {})}


def is_conversion(c: Candidate) -> bool:
    """A joiner who already works here (rejoin_of_id an active employee: an intern offered a job).
    Their bank, IDs and face are on file, so there is no pre-boarding: accepting makes them ready."""
    r = c.rejoin_of if hasattr(c, "rejoin_of") else None
    return bool(c.rejoin_of_id) and r is not None and bool(r.is_active)


def pay_parts(t: dict, india: bool = True) -> dict:
    """{amount, currency, per: day|hour|month|piece, monthly_estimate}: for the page to format in its language."""
    basis = t.get("pay_basis")
    if basis == "unpaid":
        return {"amount": None, "currency": t.get("currency"), "per": "unpaid", "monthly_estimate": None,
                "days_per_month": None}
    per = {"daily": "day", "hourly": "hour", "piece": "piece"}.get(basis, "month")
    amount = t.get("pay_rate") if per in ("day", "hour") else (None if per == "piece" else t.get("monthly_salary"))
    est = (t.get("pay_rate") or 0) * DAYS_PER_MONTH if per == "day" else None
    out = {"amount": amount, "currency": t.get("currency"), "per": per, "monthly_estimate": est,
           "days_per_month": DAYS_PER_MONTH if per == "day" else None, "stipend": basis == "stipend"}
    if india and per == "month" and basis != "stipend" and not t.get("salary_structure_id") and amount:
        out.update(basic_only=True, gross_month=round(float(amount) * 1.4, 2))   # 28 R: basic + 40 % HRA
    return out


def pay_text(t: dict, india: bool = True) -> str:
    cur, basis = t["currency"], t["pay_basis"]
    if basis == "daily":
        return f"{cur} {_money(t['pay_rate'])} per day (about {cur} {_money((t['pay_rate'] or 0) * DAYS_PER_MONTH)} a month for {DAYS_PER_MONTH} days)"
    if basis == "hourly":
        return f"{cur} {_money(t['pay_rate'])} per hour"
    if basis == "piece":
        return "by piece rate, as per the site's rate card"
    if basis == "stipend":
        return f"a stipend of {cur} {_money(t['monthly_salary'])} per month"
    if basis == "unpaid":
        return "unpaid"
    if india and not t.get("salary_structure_id"):             # 28 R: no structure: the amount is the basic
        basic = float(t["monthly_salary"] or 0)
        return (f"{cur} {_money(basic)} basic per month (gross {cur} {_money(round(basic * 1.4, 2))} with "
                f"HRA at 40 % of basic)")
    ctc = f" gross (CTC {cur} {_money(t['ctc_annual'])} a year)" if t.get("ctc_annual") else ""
    return f"{cur} {_money(t['monthly_salary'])} per month{ctc}"


def _duration(start, end) -> str | None:
    if not (start and end) or end < start:
        return None
    days = (end - start).days + 1
    months = round(days / 30.44)
    if days < 45:
        weeks = max(1, round(days / 7))
        return f"{weeks} week{'s' if weeks != 1 else ''}"
    return f"about {months} month{'s' if months != 1 else ''}"


def internship_extras(c: Candidate) -> dict:
    """The internship letter's own values (template internship_offer)."""
    college = c.college or {}
    return {"track": c.internship_track or "intern",
            "end_date": c.internship_end.strftime("%d %B %Y") if c.internship_end else "to be confirmed",
            "duration_text": _duration(c.joining_date, c.internship_end),
            "mentor_name": c.mentor.name if c.mentor else None,
            "college_name": college.get("name"), "college_course": college.get("course")}


def letter_template(c: Candidate, appointment: bool = False) -> str:
    if (c.employment_type or "") == "intern":
        return "internship_offer"
    return "appointment_letter" if appointment else "offer_letter"


_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
         "seventeen eighteen nineteen").split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def _spelled(n: int) -> str:
    """0 to 999 in words, for a letter's "ninety (90) days"."""
    n = int(n)
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + (f"-{_ONES[n % 10]}" if n % 10 else "")
    return f"{_ONES[n // 100]} hundred" + (f" and {_spelled(n % 100)}" if n % 100 else "")


def _span(days: int, of: bool = False) -> str:
    """"ninety (90) days", whole weeks as weeks ("two (2) weeks"); of: "fourteen (14) days'" before "notice"."""
    days = int(days)
    n, unit = (days // 7, "week") if days and days % 7 == 0 else (days, "day")
    return f"{_spelled(n)} ({n}) {unit}" + (("'s" if of else "") if n == 1 else ("s'" if of else "s"))


def jamaica_terms(db: Session, c: Candidate, ent) -> dict:
    """A Jamaican offer's probation and notice, from the probation policy, Exit Settings and the company's ETRP Act
    notice tiers (HR's changes show in the letter), in place of the Indian wording."""
    from app.services import exits, india_compliance, probation
    p = probation.policy_for(db, c)
    ext, own = int(p.max_extension_days or 0), int(exits.settings_of(db)["notice_days"].get("JM", 14) or 0)
    law = [f"{_span(int(t.get('weeks') or 0) * 7)} " + (f"under {_spelled(int(t['under_years']))} years of service"
                                                     if t.get("under_years") is not None else "after that")
           for t in india_compliance.rules_of(ent).get("notice_tiers") or []]
    law_text = ", ".join(law[:-1]) + f" and {law[-1]}" if len(law) > 1 else "".join(law)
    during = f"by giving {_span(p.notice_days, of=True)} written notice" if p.notice_days else "without notice"
    return {"probation_text": _span(p.length_days),
            "probation_more": f"extendable once, in writing, by up to {_span(ext)}" if ext else "with no extension",
            "notice_text": (f"During probation either party may end this employment {during}. After confirmation you "
                            f"give at least {_span(own, of=True)} written notice, and the Company gives at least the "
                            "notice the Employment (Termination and Redundancy Payments) Act sets for your years of "
                            f"service{f' ({law_text})' if law_text else ''}, or pay in lieu.")}


PROBATION_TEXT = {"IN": "six (6) months", "AE": "up to six (6) months", "SA": "ninety (90) days",
                  "QA": "up to six (6) months", "KW": "up to one hundred (100) days", "OM": "up to three (3) months",
                  "BH": "three (3) months"}


def letter_extras(db: Session, c: Candidate, t: dict, accept_by: str | None) -> dict:
    """What the offer / appointment letter templates need beyond an employee's details:
    the pay in words for daily / hourly / piece pay, the site, the shift, the country's
    probation, and "accept online by" (Phase 11 B fixes)."""
    shift_text = None
    if c.shift_id:
        from app.models.shift import Shift
        sh = db.get(Shift, c.shift_id)
        if sh is not None:
            days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
            offs = [days[d] for d in (sh.weekly_offs or []) if 0 <= int(d) <= 6]
            shift_text = (f"{sh.name} shift ({sh.start_time:%H:%M} to {sh.end_time:%H:%M})"
                          + (f", with {' and '.join(offs)} off" if offs else ""))
    ent = entity_of(db, c)
    from app.services import india_compliance, salary_structure      # 26 D: the structure's annexure, else today's rule
    table = (salary_structure.offer_table(db, t["salary_structure_id"], float(t.get("monthly_salary") or 0),
                                          c.location_id) if t.get("salary_structure_id") else None)
    india = india_compliance.is_indian(ent)                   # HRA only where payroll pays it
    from app.services import jamaica_payroll
    terms = jamaica_terms(db, c, ent) if jamaica_payroll.is_jamaica(ent) else {}
    return {**terms, "salary_table": table, "today_rule": salary_structure.today_rule(t.get("monthly_salary"), ent),
            "pay_basis": t["pay_basis"], "pay_text": pay_text(t, india), "site_name": c.location.name if c.location else None,
            "shift_text": shift_text, "has_manager": c.manager is not None,
            "probation_text": terms.get("probation_text") or PROBATION_TEXT.get(ent.country if ent else "IN"),
            "accept_by": accept_by}


# ─────────────────────────────────────────────────────────────── 48 A5: the signature fields and the reference (who signs: services/signatories)

SIGN_LINE = '<div class="sign-line">&nbsp;</div>'


def region(html: str, mark: str, inner: str) -> str:
    return re.sub(f"(<!--{mark}-->).*?(<!--/{mark}-->)", lambda m: m.group(1) + inner + m.group(2), html, flags=re.S)


def fill_signature(html: str, side: str, name: str, day: str, drawing: bytes | None = None) -> str:
    """The signature and its date in their places on the letter."""
    import base64
    e = html_lib.escape
    mark = (f"<img src='data:image/png;base64,{base64.b64encode(drawing).decode()}' style='height:38pt'/>" if drawing
            else f"<span style='font-size:13pt;font-style:italic'>{e(name)}</span>")
    html = region(html, f"sign:{side}", f"<div style='margin-top:8pt'>{mark}</div>"
                                         "<div class='sign-line' style='margin-top:2pt'>&nbsp;</div>")
    return region(html, f"date:{side}", f"<b>{e(day)}</b>")


def ref_of(o: Offer) -> str:
    """The reference printed on the letter (older letters: read from their text)."""
    saved = (o.terms or {}).get("ref_no")
    if saved:
        return saved
    m = re.search(r"Ref:\s*<b>([^<]+)</b>", o.html or "")
    return m.group(1).strip() if m else f"{'APT' if o.kind == 'appointment' else 'OFR'}/{o.candidate_id:05d}"


def site_day(db: Session, c: Candidate, at: datetime) -> str:
    from zoneinfo import ZoneInfo

    from app.services.recruit_interviews import tz_of
    return at.replace(tzinfo=ZoneInfo("UTC")).astimezone(ZoneInfo(tz_of(db, c.location_id))).strftime("%d %B %Y")


def _signed_html(db: Session, c: Candidate, o: Offer, sig: dict, drawing: bytes | None) -> str:
    """The letter with the candidate's signature in place (the company's is already on it)."""
    return fill_signature(o.html, "candidate", sig["name"], site_day(db, c, datetime.fromisoformat(sig["at"])), drawing)


def letter_html(template: str, ctx: dict) -> str:
    """A letter from its template; an error stops the sending."""
    from app.services import document_service
    try:
        return document_service.render_html(template, ctx)
    except Exception as ex:  # noqa: BLE001
        import logging

        from app.core.errors import AppError
        logging.getLogger(__name__).exception("Letter template %s failed", template)
        raise AppError(500, f"The letter could not be made: its template ({template.replace('_', ' ')}) has an error. "
                            "Nothing was sent. Ask your IT team to check the template.", code="letter_template") from ex


def render_offer(db: Session, c: Candidate, t: dict, note: str | None, accept_by: str | None = None) -> str:
    monthly = (t["monthly_salary"] if t["pay_basis"] == "monthly" else
               (t["pay_rate"] or 0) * DAYS_PER_MONTH if t["pay_basis"] == "daily" else
               (t["pay_rate"] or 0) * HOURS_PER_MONTH if t["pay_basis"] == "hourly" else 0) or 0
    manager = c.manager
    ctx = {
        "currency": t["currency"], "currency_label": "Rs." if t["currency"] == "INR" else t["currency"],
        "company": {**org_scope.letterhead(entity_of(db, c)), "name": t["company"]},
        "employee": {"id": 0, "name": c.name, "email": c.email or "", "department": c.department,
                     "designation": c.designation, "monthly_salary": float(monthly),
                     "join_date": c.joining_date.strftime("%d %B %Y"), "phone": c.phone,
                     "employment_type": (c.employment_type or "full_time").replace("_", " ").title()},
        "manager_name": manager.name if manager else "HR Manager",
        "manager_designation": manager.designation if manager else "HR Department",
        "leave_balance": {}, "today": datetime.utcnow().strftime("%d %B %Y"),
        "ref_no": t.get("ref_no") or f"OFR/{datetime.utcnow():%Y}/{c.id:05d}", "message": "", "subject": "", "remarks": "",
        "note": (note or "").strip(),
        **letter_extras(db, c, t, accept_by),
        "position": c.designation, "start_date": c.joining_date.strftime("%d %B %Y"), "new_position": "",
        "effective_date": "", "revised_salary": "", "last_working_day": "",
    }
    if (c.employment_type or "") == "intern":
        ctx.update(internship_extras(c))
    return letter_html(letter_template(c), ctx)


def offer_deadline(db: Session, c: Candidate, days: int):
    """The last day to answer (§70: in working days at the site) and its end there (naive UTC). Never after the
    joining day."""
    from zoneinfo import ZoneInfo
    from app.services import recruit_core
    from app.services.recruit_interviews import tz_of
    tz = ZoneInfo(tz_of(db, c.location_id))
    today = datetime.now(tz).date()
    if c.joining_date and c.joining_date < today:
        raise HTTPException(409, f"The joining day ({c.joining_date:%d %b %Y}) has passed: change it, then make the offer")
    ent = entity_of(db, c)
    last = recruit_core.working_days_after(db, ent.id if ent else None, c.location_id, today, days)
    if c.joining_date and last > c.joining_date:
        last = c.joining_date
    end = datetime.combine(last, datetime.max.time().replace(second=0, microsecond=0), tzinfo=tz)
    return last, end.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


def above_band_of(db: Session, c: Candidate, terms: dict) -> str | None:
    """§66 phase 1: the letter's pay above its vacancy's band (a joiner added by hand has no vacancy)."""
    from app.models.recruit import Application
    from app.services import recruit_interviews
    app = (db.query(Application).filter(Application.candidate_id == c.id)
           .execution_options(skip_scope=True).order_by(Application.id.desc()).first())
    return recruit_interviews.above_band(app.vacancy, terms) if app is not None and app.vacancy is not None else None


def application_of(db: Session, c: Candidate):
    from app.models.recruit import Application
    return (db.query(Application).filter(Application.candidate_id == c.id)
            .execution_options(skip_scope=True).order_by(Application.id.desc()).first())


def with_jd(db: Session, c: Candidate, html: str) -> str:
    """§70: the approved job description (the requisition's, else the vacancy's) as the letter's last page."""
    from app.services import recruit_core, recruit_panel
    if not recruit_core.settings_of(db)["offer_attach_jd"]:
        return html
    app = application_of(db, c)
    jd = recruit_panel.job_description(app) if app is not None and app.vacancy is not None else None
    if not jd:
        return html
    page = ('<div style="page-break-before: always;"><h3>Annexure: Job Description</h3><p>'
            + html_lib.escape(jd).replace("\n", "<br/>") + "</p></div>")
    at = html.lower().rfind("</body>")
    return html[:at] + page + html[at:] if at >= 0 else html + page


def make_offer(db: Session, c: Candidate, user: Employee, note: str | None, days: int | None,
               signatory_id: int | None = None) -> Offer:
    if c.status not in ("selected", "offered", "declined", "expired"):
        raise HTTPException(409, f"{c.name} is {c.status}: an offer can't be made now")
    for o in c.offers:
        if o.status in ("draft", "sent") and (o.kind or "offer") == "offer":
            o.status = "withdrawn"
    if days is None:
        from app.services import recruit_core
        days = recruit_core.settings_of(db)["offer_reply_days"]
    last, expires = offer_deadline(db, c, days)
    _revoke_links(db, c, "offer")
    t = {**terms_of(db, c), "ref_no": f"OFR/{datetime.utcnow():%Y}/{c.id:05d}"}
    above = above_band_of(db, c, t)
    if above:
        t["above_band"] = above
    html = with_jd(db, c, render_offer(db, c, t, note, accept_by=last.strftime("%d %B %Y")))
    o = Offer(candidate=c, kind="offer", version=len([x for x in c.offers if (x.kind or "offer") == "offer"]) + 1,
              status="draft", terms=t, html=html, html_sha256=sha(html),
              note=note, expires_at=expires, created_by=user.id)
    db.add(o)
    db.flush()
    if signatory_id:
        from app.services import signatories
        signatories.ask(db, o, user, signatories.pick(db, c, user, signatory_id))
    db.commit()
    db.refresh(o)
    return o


def public_base(request_base: str | None) -> str:
    """The app address for links: PUBLIC_APP_URL; else the caller's Origin / address only when CORS allows
    it (2026-12-08 sweep: a public signer's Origin can't move the next person's link), else the last
    address HR used."""
    if (settings.PUBLIC_APP_URL or "").strip():
        return settings.PUBLIC_APP_URL.strip().rstrip("/")
    from app.core.config import trusted_origin
    from app.services.recruit_core import LAST_BASE
    return (trusted_origin(request_base) or LAST_BASE["url"] or "").rstrip("/")


def send_offer(db: Session, o: Offer, user: Employee, base: str) -> dict:
    from app.services import messaging
    c = o.candidate
    if o.status not in ("draft", "sent"):
        raise HTTPException(409, f"This offer is {o.status}")
    if o.expires_at < datetime.utcnow():
        raise HTTPException(409, "This offer's date has passed: make a new one")
    if o.status == "draft":
        from app.services import signatories
        if (o.kind or "offer") == "offer" and "above_band" not in (o.terms or {}):   # a draft from before §66
            above = above_band_of(db, c, o.terms or {})
            if above:
                o.terms = {**o.terms, "above_band": above}
        signatories.ensure_signed(o)                          # 48 A5
    raw = new_link(db, c, "offer", o, o.expires_at)
    url = f"{base}/offer/{raw}"
    o.status, o.sent_at, o.sent_by = "sent", datetime.utcnow(), user.id
    c.status = "offered"
    db.commit()
    ent = entity_of(db, c)
    log = messaging.notify_phone(db, c.phone, ent.country if ent else None, "offer_sent", lang=c.language,
                                 candidate_id=c.id, name=c.name.split(" ")[0], company=o.terms.get("company"), link=url)
    cfg = messaging.settings_of(db)
    _emit(db, "offer.sent", c, o)
    return {"link": url, "message": log.status if log else ("off" if cfg["provider"] == "off" else "not sent"),
            "otp_required": otp_required(db)}


def _emit(db: Session, event: str, c: Candidate, o: Offer | None = None, **extra) -> None:
    from app.services import webhooks
    webhooks.emit(db, event, {"candidate_id": c.id, "name": c.name, "designation": c.designation,
                              "department": c.department, "location_id": c.location_id,
                              "joining_date": c.joining_date.isoformat(), "pay_basis": c.pay_basis,
                              "offer_id": o.id if o else None, **extra})


# ─────────────────────────────────────────────────────────────── links

def new_link(db: Session, c: Candidate, purpose: str, offer: Offer | None, expires_at: datetime) -> str:
    _revoke_links(db, c, purpose)
    from app.services import secretbox
    raw = secrets.token_urlsafe(32)
    db.add(CandidateLink(candidate_id=c.id, purpose=purpose, offer_id=offer.id if offer else None,
                         token_sha256=sha(raw), token_sealed=secretbox.seal(raw), expires_at=expires_at))
    db.flush()
    return raw


def live_token(db: Session, c: Candidate, purpose: str) -> str | None:
    """The candidate's current link for `purpose` (not replaced, not expired), to show or send again."""
    from app.services import secretbox
    l = (db.query(CandidateLink).filter(CandidateLink.candidate_id == c.id, CandidateLink.purpose == purpose,
                                        CandidateLink.revoked_at.is_(None), CandidateLink.expires_at > datetime.utcnow())
         .order_by(CandidateLink.id.desc()).first())
    try:
        return secretbox.open_(l.token_sealed) if l and l.token_sealed else None
    except Exception:  # noqa: BLE001  (SECRET_KEY changed: a new link is made instead)
        return None


def _revoke_links(db: Session, c: Candidate, purpose: str) -> None:
    for l in db.query(CandidateLink).filter(CandidateLink.candidate_id == c.id, CandidateLink.purpose == purpose,
                                            CandidateLink.revoked_at.is_(None)):
        l.revoked_at = datetime.utcnow()


def link(db: Session, raw: str, purpose: str) -> CandidateLink:
    if not raw or len(raw) > 100:
        raise HTTPException(404, "This link is not valid. Check that you opened the whole link from the message.")
    l = db.query(CandidateLink).filter(CandidateLink.token_sha256 == sha(raw), CandidateLink.purpose == purpose).first()
    if l is None:
        raise HTTPException(404, "This link is not valid. Check that you opened the whole link from the message.")
    if l.offer is not None and l.offer.status == "sent" and l.offer.expires_at < datetime.utcnow():
        expire_offers(db)                                   # past its date: expired now, not at the next hourly run
    if l.revoked_at is not None or (l.offer is not None and l.offer.status in ("expired", "withdrawn")):
        newer = any(o.id > (l.offer_id or 0) and (o.kind or "offer") == (l.offer.kind if l.offer else "offer")
                    and o.status in ("draft", "sent", "accepted") for o in l.candidate.offers)
        if l.offer is not None and l.offer.status == "expired":
            raise HTTPException(410, "This offer has expired. Please ask HR to send you a new one.")
        if newer or l.offer is None:
            raise HTTPException(410, "This link was replaced by a newer one. Please open the latest message from HR.")
        raise HTTPException(410, "This offer was withdrawn. Please contact HR if you have questions.")
    if l.expires_at < datetime.utcnow() and not (l.offer and l.offer.status in ("accepted", "declined")):
        raise HTTPException(410, "This link has expired. Please ask HR to send you a new one.")
    if l.opened_at is None:
        l.opened_at = datetime.utcnow()
        db.commit()
    return l


def mask(phone: str) -> str:
    return phone[:3] + "•" * max(len(phone) - 7, 0) + phone[-4:] if len(phone) > 7 else phone


def otp_required(db: Session) -> bool:
    """No way to send a code (messaging off): the link alone opens it."""
    from app.services import messaging
    return messaging.settings_of(db)["provider"] != "off"


def send_otp(db: Session, l: CandidateLink) -> dict:
    from app.services import messaging
    now = datetime.utcnow()
    if not otp_required(db):
        return {"sent_to": None, "resend_in": 0, "otp_required": False}
    if l.locked_until and l.locked_until > now:
        raise HTTPException(429, f"Too many wrong codes. Try again after {l.locked_until:%H:%M} UTC.",
                            headers={"Retry-After": str(int((l.locked_until - now).total_seconds()))})
    pending = bool(l.otp_sha256) and bool(l.otp_expires_at) and l.otp_expires_at > now   # sent, not used yet
    if pending and l.otp_sent_at and (now - l.otp_sent_at).total_seconds() < OTP_GAP:
        wait = OTP_GAP - int((now - l.otp_sent_at).total_seconds())
        from app.core.errors import AppError                # the code already sent still works
        raise AppError(429, f"A code was just sent. You can ask for a new one in {wait} seconds.",
                       code="otp_recently_sent", headers={"Retry-After": str(wait)})
    recent = [t for t in (l.otp_sends or []) if now.timestamp() - t < 3600]
    if len(recent) >= OTP_PER_HOUR:
        raise HTTPException(429, "Too many codes asked for in an hour. Please try again later.",
                            headers={"Retry-After": "900"})
    code = f"{secrets.randbelow(1_000_000):06d}"
    l.otp_sha256 = sha(f"{l.id}:{code}")
    l.otp_expires_at, l.otp_sent_at = now + OTP_TTL, now
    l.otp_sends = [*recent, now.timestamp()]
    db.commit()
    c = l.candidate
    ent = entity_of(db, c)
    log = messaging.notify_phone(db, c.phone, ent.country if ent else None, "candidate_otp", lang=c.language,
                                 candidate_id=c.id, code=code)
    if log is None:
        raise HTTPException(503, "We could not send the code just now. Please try again in a minute.")
    return {"sent_to": mask(log.to), "resend_in": OTP_GAP, "otp_required": True}


def _open_links(db: Session, c: Candidate) -> list[CandidateLink]:
    return (db.query(CandidateLink).filter(CandidateLink.candidate_id == c.id, CandidateLink.revoked_at.is_(None),
                                           CandidateLink.expires_at > datetime.utcnow()).all())


def codes_of(db: Session, c: Candidate) -> dict:
    """48 B7: codes asked for in the last hour on their open links (never the code itself)."""
    now = datetime.utcnow().timestamp()
    used = max([len([t for t in (l.otp_sends or []) if now - t < 3600]) for l in _open_links(db, c)] or [0])
    return {"used": used, "limit": OTP_PER_HOUR, "blocked": used >= OTP_PER_HOUR}


def allow_codes(db: Session, c: Candidate) -> dict:
    """HR lets the joiner ask again; the limit itself stays, and so does the pause after wrong codes."""
    if not codes_of(db, c)["blocked"]:
        raise HTTPException(409, f"{c.name} can still ask for a code")
    for l in _open_links(db, c):
        l.otp_sends = []
    db.commit()
    return codes_of(db, c)


def times_of(db: Session, c: Candidate) -> dict:
    """48 B9: when pre-boarding started, they were ready, and they were hired."""
    from app.models.audit_log import AuditLog
    from app.models.preboarding import Preboarding
    first = (db.query(CandidateLink.created_at).filter(CandidateLink.candidate_id == c.id,
                                                       CandidateLink.purpose == "preboarding")
             .order_by(CandidateLink.id).first())
    pb = db.query(Preboarding).filter(Preboarding.candidate_id == c.id).first()
    hired = None
    if c.status == "hired" and c.employee_id:
        for a in (db.query(AuditLog).filter(AuditLog.action == "employee_hired", AuditLog.resource_id == str(c.employee_id))
                  .order_by(AuditLog.id.desc())):
            if (a.details or {}).get("candidate_id") == c.id:
                hired = a.timestamp
                break
    iso = lambda d: d.isoformat() if d else None
    return {"preboarding": iso(first[0] if first else None), "ready": iso(pb.ready_at if pb else None), "hired": iso(hired)}


def verify_otp(db: Session, l: CandidateLink, code: str) -> str:
    now = datetime.utcnow()
    if l.locked_until and l.locked_until > now:
        raise HTTPException(429, f"Too many wrong codes. Try again after {l.locked_until:%H:%M} UTC.",
                            headers={"Retry-After": str(int((l.locked_until - now).total_seconds()))})
    if not l.otp_sha256 or not l.otp_expires_at:
        raise HTTPException(409, "Ask for a code first.")
    if l.otp_expires_at < now:
        raise HTTPException(410, "This code has expired. Ask for a new one.")
    if not hmac.compare_digest(l.otp_sha256, sha(f"{l.id}:{(code or '').strip()}")):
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
    l.otp_sha256, l.otp_fails, l.verified_at = None, 0, now                    # a code works once
    db.commit()
    return session_for(l)


def session_for(l: CandidateLink) -> str:
    exp = int(time.time()) + (LETTER_SESSION_TTL if l.purpose == "offer" else SESSION_TTL)
    msg = f"{l.id}.{exp}"
    sig = hmac.new(settings.SECRET_KEY.encode(), f"candidate-link:{msg}".encode(), hashlib.sha256).hexdigest()
    return f"{msg}.{sig}"


def check_session(db: Session, l: CandidateLink, token: str | None) -> None:
    if not otp_required(db):
        return
    try:
        lid, exp, sig = (token or "").split(".")
        good = hmac.new(settings.SECRET_KEY.encode(), f"candidate-link:{lid}.{exp}".encode(), hashlib.sha256).hexdigest()
        ok = int(lid) == l.id and int(exp) > time.time() and hmac.compare_digest(sig, good)
    except (ValueError, TypeError):
        ok = False
    if not ok:
        raise HTTPException(401, "Please enter the code sent to your phone first.")


# ─────────────────────────────────────────────────────────────── deciding

def _norm(name: str) -> str:
    return " ".join("".join(ch for ch in name.casefold() if ch.isalnum() or ch.isspace()).split())


MAX_DRAWING = 300 * 1024


def drawing_bytes(data_url: str | None) -> bytes | None:
    """28 O: the signature drawn on the screen: a PNG (data URL or base64), not empty, not too big."""
    import base64
    import io as _io
    if not data_url:
        return None
    raw = str(data_url).split(",", 1)[1] if str(data_url).startswith("data:") else str(data_url)
    try:
        png = base64.b64decode(raw, validate=True)
    except ValueError:
        png = b""
    if png[:8] != b"\x89PNG\r\n\x1a\n" or len(png) > MAX_DRAWING:
        raise HTTPException(422, [{"loc": ["body", "drawing"], "type": "value_error",
                                   "msg": "Sign in the box with your finger"}])
    from PIL import Image
    img = Image.open(_io.BytesIO(png)).convert("LA")
    inked = sum(1 for lum, a in img.getdata() if a > 40 and lum < 200)
    if inked < 80:
        raise HTTPException(422, [{"loc": ["body", "drawing"], "type": "value_error",
                                   "msg": "The signature is empty: sign in the box"}])
    return png


def view_mark(c: Candidate) -> str:
    """28 O: the watermark on the letter's page images."""
    return f"{c.name} | {mask(c.phone or '')} | {datetime.utcnow():%d %b %Y %H:%M} UTC"


def signed_pdf(db: Session, c: Candidate, o: Offer, sig: dict, drawing: bytes | None, prefix: str) -> tuple[str, str]:
    """28 O: the letter with the acceptance record (and the drawn signature), sealed with the company's seal and
    stored encrypted. Returns (file name, SHA-256 of the sealed PDF)."""
    from app.services import document_service, filestore, pdf_seal
    if drawing:
        dname = f"{prefix}-{c.id}-v{o.version}-sig-{secrets.token_hex(4)}.png"
        filestore.write(os.path.join(OFFERS_DIR, dname), drawing)
        sig["drawing_file"] = dname
    body = _signed_html(db, c, o, sig, drawing)
    doc = body.replace("</body>", _audit_html(c, o, sig, drawing) + "</body>") if "</body>" in body \
        else body + _audit_html(c, o, sig, drawing)
    pdf = document_service.html_to_pdf(doc)
    try:
        pdf = pdf_seal.seal_pdf(db, entity_of(db, c), pdf, f"Accepted electronically by {sig['name']}")
        sig["sealed"] = True
    except Exception as e:  # noqa: BLE001  (an acceptance is never lost over the seal)
        import logging
        logging.getLogger(__name__).warning("PDF seal failed: %s", e)
        sig["sealed"] = False
    os.makedirs(OFFERS_DIR, exist_ok=True)
    name = f"{prefix}-{c.id}-v{o.version}-{secrets.token_hex(6)}.pdf"
    filestore.write(os.path.join(OFFERS_DIR, name), pdf, scan=False)
    return name, sha(pdf)


def countersigned_pdf(db: Session, c: Candidate, o: Offer, hr_name: str, hr_drawing: bytes | None) -> tuple[str, str]:
    """28 O: the letter again with the candidate's record and HR's countersignature, sealed again (a new file;
    the candidate-signed one is kept)."""
    import base64

    from app.services import document_service, filestore, pdf_seal
    sig = dict(o.signature or {})
    cand_drawing = None
    if sig.get("drawing_file"):
        try:
            cand_drawing = filestore.read(os.path.join(OFFERS_DIR, os.path.basename(sig["drawing_file"])))
        except HTTPException:
            cand_drawing = None
    e = html_lib.escape
    counter = ("<div style='font-family:Helvetica,Arial,sans-serif;font-size:11px;margin-top:14px'>"
               "<h3>Countersigned for the company</h3>"
               f"<p>{e(hr_name)}, {datetime.utcnow():%d %b %Y %H:%M} UTC</p>"
               + (f"<img src='data:image/png;base64,{base64.b64encode(hr_drawing).decode()}' "
                  "style='height:60px;border-bottom:1px solid #333'/>" if hr_drawing else "")
               + "</div>")
    extra = _audit_html(c, o, sig, cand_drawing) + counter
    body = fill_signature(_signed_html(db, c, o, sig, cand_drawing), "company", hr_name,
                          site_day(db, c, datetime.utcnow()), hr_drawing)
    doc = body.replace("</body>", extra + "</body>") if "</body>" in body else body + extra
    pdf = document_service.html_to_pdf(doc)
    try:
        pdf = pdf_seal.seal_pdf(db, entity_of(db, c), pdf, f"Countersigned by {hr_name}")
    except Exception as ex:  # noqa: BLE001
        import logging
        logging.getLogger(__name__).warning("PDF seal failed: %s", ex)
    name = f"{(o.kind or 'offer')}-{c.id}-v{o.version}-countersigned-{secrets.token_hex(6)}.pdf"
    filestore.write(os.path.join(OFFERS_DIR, name), pdf, scan=False)
    return name, sha(pdf)


def _audit_html(c: Candidate, o: Offer, sig: dict, drawing: bytes | None = None) -> str:
    what = "appointment letter" if (o.kind or "offer") == "appointment" else "offer"
    e = html_lib.escape
    who, signed = (o.terms or {}).get("signatory") or {}, (o.terms or {}).get("sign") or {}
    company = ([("Signed for the company by", f"{who['name']}, {who['designation']}"), ("Authority", who["authority"]),
                ("Signed for the company at (UTC)", signed["at"])] if who and signed.get("status") == "signed" else [])
    rows = [*company, ("Accepted by (typed name)", sig["name"]), ("Accepted at (UTC)", sig["at"]),
            ("Phone verified with a one-time code",
             (sig.get("phone") or "").replace("•", "x") or "not required (messaging off)"),   # the PDF font has no "•"
            ("Code verified at (UTC)", sig.get("verified_at") or "-"), ("IP address", sig.get("ip") or "-"),
            ("Browser", (sig.get("agent") or "-")[:160]), (what.title(), f"Version {o.version}, reference {ref_of(o)}"),
            ("SHA-256 of the letter as shown", o.html_sha256)]
    body = "".join(f"<tr><td style='padding:4px 8px;border:1px solid #ccc;width:38%'><b>{e(k)}</b></td>"
                   f"<td style='padding:4px 8px;border:1px solid #ccc;font-family:monospace'>{e(str(v))}</td></tr>"
                   for k, v in rows)
    drawn = ""
    if drawing:                                           # 28 O: the signature drawn on the screen
        import base64
        drawn = ("<p style='margin-top:10px'><b>Signature (drawn on the screen):</b></p>"
                 f"<img src='data:image/png;base64,{base64.b64encode(drawing).decode()}' "
                 "style='height:70px;border-bottom:1px solid #333'/>"
                 f"<p>{e(sig['name'])}</p>")
    how = "signed it on the screen and typed their full name" if drawing else "accepted it by typing their full name"
    return ("<div style='page-break-before:always;font-family:Helvetica,Arial,sans-serif;font-size:11px'>"
            "<h3>Electronic acceptance record</h3>"
            f"<p>The candidate opened this {what} from a link sent to their phone, confirmed it with a one-time code "
            f"and {how}. The file is sealed with the company's digital seal: a change to it shows.</p>"
            f"<table style='border-collapse:collapse;width:100%'>{body}</table>{drawn}</div>")


def accept(db: Session, l: CandidateLink, full_name: str, ip: str | None, agent: str | None,
           drawing: bytes | None = None) -> Offer:
    o, c = l.offer, l.candidate
    if o is None or o.status != "sent":
        raise HTTPException(409, f"This offer is {o.status if o else 'gone'}" + (": thank you!" if o and o.status == "accepted" else ""))
    if o.expires_at < datetime.utcnow():
        raise HTTPException(410, "This offer has expired. Please ask HR to send you a new one.")
    if _norm(full_name) != _norm(c.name):
        raise HTTPException(422, [{"loc": ["body", "full_name"], "type": "value_error",
                                   "msg": "Type your full name exactly as it is written on the letter."}])
    now = datetime.utcnow()
    sig = {"name": full_name.strip(), "at": now.isoformat(timespec="seconds"), "ip": ip, "agent": agent,
           "phone": mask(c.phone) if otp_required(db) else None,
           "verified_at": l.verified_at.isoformat(timespec="seconds") if l.verified_at else None}
    name, digest = signed_pdf(db, c, o, sig, drawing, "offer")             # 28 O: drawn, sealed, encrypted
    o.status, o.decided_at, o.signature, o.pdf_file, o.pdf_sha256 = "accepted", now, sig, name, digest
    c.status = "accepted"
    db.commit()
    _emit(db, "offer.accepted", c, o)
    from app.services.notification_service import notify
    for hr in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True):  # noqa: E712
        notify(db, hr.id, title="Offer accepted", message=f"{c.name} accepted the {c.designation} offer "
               f"(joining {c.joining_date:%d %b %Y}).", category="approval", link=f"/joiners/{c.id}", commit=False)
    db.commit()
    return o


def decline(db: Session, l: CandidateLink, reason: str) -> Offer:
    o, c = l.offer, l.candidate
    if o is None or o.status != "sent":
        raise HTTPException(409, f"This offer is {o.status if o else 'gone'}")
    o.status, o.decided_at, o.decline_reason = "declined", datetime.utcnow(), (reason or "").strip()[:500] or None
    c.status = "declined"
    db.commit()
    _emit(db, "offer.declined", c, o, reason=o.decline_reason)
    from app.services.notification_service import notify
    nxt = next_choice(db, c)
    for hr in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True):  # noqa: E712
        notify(db, hr.id, title="Offer declined", message=f"{c.name} declined the {c.designation} offer"
               + (f": {o.decline_reason}" if o.decline_reason else ".")
               + (f" Offer to the next candidate: {nxt['name']}." if nxt else ""), category="approval",
               link=f"/joiners/{c.id}", commit=False)
    db.commit()
    return o


def expire_offers(db: Session, now: datetime | None = None) -> int:
    now = now or datetime.utcnow()
    n = 0
    lapsed = []
    for o in db.query(Offer).filter(Offer.status == "sent", Offer.expires_at < now):
        o.status = "expired"
        if o.candidate.status == "offered":
            o.candidate.status = "expired"
            lapsed.append(o.candidate)
        n += 1
    if n:
        db.commit()
    from app.services.notification_service import notify
    for c in lapsed:                                       # §70: the next ranked choice, when there is one
        nxt = next_choice(db, c)
        app = application_of(db, c)
        v = app.vacancy if app is not None else None
        if nxt and v is not None:
            for pid in {v.recruiter_id or v.created_by} - {None}:
                notify(db, pid, title="Offer lapsed", message=f"{c.name} did not answer the {c.designation} offer. "
                       f"Offer to the next candidate: {nxt['name']}.", category="approval", link=f"/joiners/{c.id}")
    return n


def drop(db: Session, c: Candidate, reason: str, by: Employee, request=None) -> Candidate:
    """The joiner is dropped: open offers withdrawn, their links closed."""
    from app.services.audit_service import log_action
    if c.status in ("hired", "dropped"):
        raise HTTPException(409, f"{c.name} is already {c.status}")
    if not (reason or "").strip():
        raise HTTPException(422, [{"loc": ["body", "reason"], "msg": "Say why", "type": "missing"}])
    for o in c.offers:
        if o.status in ("draft", "sent"):
            o.status = "withdrawn"
    _revoke_links(db, c, "offer")
    c.status, c.drop_reason = "dropped", reason.strip()[:300]
    db.commit()
    from app.models.journey import Journey
    from app.services import helpdesk                             # Phase 5: IT stops preparing access
    for j in db.query(Journey).filter(Journey.candidate_id == c.id):
        helpdesk.note_on_joiner_tickets(db, j, "The joiner is not joining", close=True)
    log_action(db, "candidate_dropped", by.id, {"name": c.name, "reason": c.drop_reason}, request=request,
               resource_type="candidate", resource_id=c.id)
    return c


def reserves(db: Session, v) -> list:
    """§70: the vacancy's ranked 2nd / 3rd choices still open, in rank order."""
    from app.models.recruit import OPEN_STAGES, Applicant, Application
    return (db.query(Application).join(Applicant, Applicant.id == Application.applicant_id)
            .execution_options(skip_scope=True)
            .filter(Application.vacancy_id == v.id, Application.reserve_rank.isnot(None),
                    Application.stage.in_(OPEN_STAGES), Application.candidate_id.is_(None),
                    Applicant.erased_at.is_(None)).order_by(Application.reserve_rank).all())


def next_choice(db: Session, c: Candidate) -> dict | None:
    app = application_of(db, c)
    if app is None or app.vacancy is None or c.status not in ("declined", "expired"):
        return None
    rows = reserves(db, app.vacancy)
    if not rows:
        return None
    a = rows[0].applicant
    return {"application_id": rows[0].id, "name": a.name, "rank": rows[0].reserve_rank, "has_phone": bool(a.phone)}


SELECT_TERMS = ("location_id", "department", "designation", "reporting_manager_id", "shift_id", "employment_type",
                "pay_basis", "monthly_salary", "pay_rate", "salary_structure_id", "ctc_annual", "notes",
                "internship_track", "internship_end", "mentor_id", "grade_id")


def offer_next(db: Session, c: Candidate, user: Employee, joining_date=None, phone: str | None = None) -> dict:
    """§70: the 1st choice declined or let the offer lapse: they are dropped, and the next ranked choice becomes a
    joiner with the same terms. No ranked choice left: the vacancy goes back to shortlisting (paused if it was
    filled)."""
    from datetime import date as date_cls

    from app.models.recruit import Requisition
    from app.services import recruit_core as rc
    from app.services import recruit_interviews as ri
    from app.services.audit_service import log_action
    if c.status not in ("declined", "expired"):
        raise HTTPException(409, f"{c.name} has not declined the offer or let it lapse")
    app1 = application_of(db, c)
    if app1 is None or app1.vacancy is None:
        raise HTTPException(409, "This joiner did not come from a vacancy")
    v = app1.vacancy
    rows = reserves(db, v)
    nxt = rows[0] if rows else None
    day = joining_date or c.joining_date
    if nxt is not None:
        if day is None or day < date_cls.today():
            raise HTTPException(422, [{"loc": ["body", "joining_date"], "msg": "The joining day has passed: pick a new one",
                                       "type": "value_error"}])
        if not nxt.applicant.phone:
            ph, _ = rc.check_contact(phone, None) if phone else (None, None)
            if not ph:
                raise HTTPException(422, [{"loc": ["body", "phone"], "msg": f"Add {nxt.applicant.name}'s phone number",
                                           "type": "value_error"}])
            nxt.applicant.phone = ph
    why = "Declined the offer" if c.status == "declined" else "Offer lapsed"
    drop(db, c, why, user)
    rc.move(db, app1, "withdrawn", by=user.id, reason=why)
    app1.reserve_rank = None
    if v.status == "filled":
        v.status = "paused"
        req = db.get(Requisition, v.requisition_id) if v.requisition_id else None
        if req is not None and req.status == "filled":
            req.status = "approved"
    db.commit()
    if nxt is None:
        log_action(db, "offer_next", user.id, {"from": c.id, "to": None, "vacancy": v.code},
                   resource_type="candidate", resource_id=c.id)
        db.commit()
        return {"no_reserve": True, "vacancy_status": v.status}
    data = {k: getattr(c, k) for k in SELECT_TERMS}
    data.update(joining_date=day, tell=False)
    nxt.reserve_rank = None
    db.flush()
    new_c, dup, filled, warning = ri.select(db, nxt, data, user)
    log_action(db, "offer_next", user.id, {"from": c.id, "to": new_c.id, "vacancy": v.code},
               resource_type="candidate", resource_id=c.id)
    db.commit()
    return {"candidate": view(new_c), "application_id": nxt.id, "band_warning": warning, "vacancy_status": v.status}


__all__ = ["duplicates", "view", "make_offer", "send_offer", "link", "send_otp", "verify_otp", "check_session",
           "accept", "decline", "expire_offers"]
