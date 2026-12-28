"""
Phase 14 B: helpdesk.

  working hours      settings(): working days and hours (site time), the site's holidays skipped;
                     add_working() / working_between() for the SLA due times and the pause
  tickets            create / reply / note / assign / set_status / reopen / rate / withdraw
  who sees what      the person: their own (no internal notes); the category's owners (per site) and
                     HR: the rest; grievances (confidential): only the committee (each view audited);
                     §78 C: a restricted grievance only the members named on it
  run_due(now)       every 15 minutes: a reminder at 80% of a time limit, an escalation at the breach
                     (each once), resolved tickets closed after 7 days without a reply
  suggest()          before a ticket: help articles and HR policies by simple text search, and a short
                     answer from the AI (the company's own texts only; never for grievances); falls back
                     to the matches when the AI is slow or away
"""
from __future__ import annotations

import json
import os
import re
import secrets
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, selectinload

from app.core.langs import LANGS, LETTERS
from app.models.app_setting import AppSetting
from app.models.employee import Employee
from app.models.helpdesk import (ACTIVE, PRIORITIES, HelpArticle, HelpCategory, HelpCommittee, HelpDeflection,
                                 HelpMessage, HelpTicket)

SETTINGS_KEY = "helpdesk"
DEFAULT_SETTINGS = {"days": [0, 1, 2, 3, 4, 5], "start": "09:30", "end": "18:30", "close_after_days": 7}
FILES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "help")
MAX_FILE = 8 * 1024 * 1024
MAX_FILES = 5
TYPES = {"application/pdf": (b"%PDF",), "image/jpeg": (b"\xff\xd8",), "image/png": (b"\x89PNG",), "image/webp": (b"RIFF",)}
AI_TIMEOUT = 25
H, DAY = 60, 9 * 60
DEFAULT_CATEGORIES = [
    ("HR", "users", "Policies, letters, leave rules, your records", False, 8 * H, 3 * DAY, 1),
    ("Payroll", "wallet", "Salary, payslips, deductions, tax", False, 8 * H, 3 * DAY, 2),
    ("Attendance", "clock", "Punches, shifts, corrections", False, 8 * H, 3 * DAY, 3),
    ("IT", "laptop", "Laptop, phone, email, the app, access", False, 4 * H, 2 * DAY, 4),
    ("Admin / facilities", "building", "Canteen, transport, uniforms, the building", False, 4 * H, 2 * DAY, 5),
    ("Other", "help", "Anything else", False, 8 * H, 3 * DAY, 6),
    ("Grievance (confidential)", "shield", "Harassment, unfair treatment, safety: only the committee sees it",
     True, 2 * DAY, 15 * DAY, 7),
]
# 29 A: the seeded categories in Hindi and Arabic (a native speaker checks them); HR's own via HelpCategory.i18n
DEFAULT_I18N = {
    "HR": {"hi": ("एचआर", "नीतियाँ, पत्र, छुट्टी के नियम, आपके रिकॉर्ड"),
           "ar": ("الموارد البشرية", "السياسات والخطابات وقواعد الإجازات وسجلاتك"),
           "mr": ("HR", "पॉलिसी, पत्रे, रजेचे नियम, तुमचे रेकॉर्ड"),
           "ta": ("HR", "கொள்கைகள், கடிதங்கள், விடுப்பு விதிகள், உங்கள் பதிவுகள்"),
           "te": ("HR", "పాలసీలు, లెటర్‌లు, సెలవు నియమాలు, మీ రికార్డులు"),
           "kn": ("HR", "ನೀತಿಗಳು, ಪತ್ರಗಳು, ರಜೆ ನಿಯಮಗಳು, ನಿಮ್ಮ ದಾಖಲೆಗಳು"),
           "bn": ("HR", "নীতি, চিঠি, ছুটির নিয়ম, আপনার রেকর্ড"),
           "ml": ("HR", "നയങ്ങൾ, കത്തുകൾ, ലീവ് നിയമങ്ങൾ, നിങ്ങളുടെ രേഖകൾ"),
           "ur": ("HR", "پالیسیاں، خطوط، چھٹی کے اصول، آپ کا ریکارڈ")},
    "Payroll": {"hi": ("वेतन", "तनख्वाह, पे-स्लिप, कटौती, टैक्स"), "ar": ("الرواتب", "الراتب وقسائم الرواتب والخصومات والضرائب"),
                "mr": ("पगार", "पगार, पेस्लिप, कपात, कर"),
                "ta": ("சம்பளம்", "சம்பளம், பேஸ்லிப்புகள், பிடித்தங்கள், வரி"),
                "te": ("పేరోల్", "జీతం, పేస్లిప్‌లు, కోతలు, పన్ను"),
                "kn": ("ಪೇರೋಲ್", "ಸಂಬಳ, ಪೇಸ್ಲಿಪ್‌ಗಳು, ಕಡಿತಗಳು, ತೆರಿಗೆ"),
                "bn": ("পে-রোল", "বেতন, পে-স্লিপ, কাটা টাকা, ট্যাক্স"),
                "ml": ("ശമ്പളം", "ശമ്പളം, പേസ്ലിപ്പുകൾ, കിഴിവുകൾ, നികുതി"),
                "ur": ("پے رول", "تنخواہ، پے سلپ، کٹوتیاں، ٹیکس")},
    "Attendance": {"hi": ("हाज़िरी", "पंच, शिफ़्ट, सुधार"), "ar": ("الحضور", "البصمات والورديات والتصحيحات"),
                   "mr": ("हजेरी", "पंच, शिफ्ट, दुरुस्त्या"),
                   "ta": ("வருகை", "பஞ்ச்கள், ஷிஃப்டுகள், திருத்தங்கள்"),
                   "te": ("హాజరు", "పంచ్‌లు, షిఫ్ట్‌లు, సవరణలు"),
                   "kn": ("ಹಾಜರಾತಿ", "ಪಂಚ್‌ಗಳು, ಶಿಫ್ಟ್‌ಗಳು, ತಿದ್ದುಪಡಿಗಳು"),
                   "bn": ("হাজিরা", "পাঞ্চ, শিফট, সংশোধন"),
                   "ml": ("ഹാജർ", "പഞ്ചുകൾ, ഷിഫ്റ്റുകൾ, തിരുത്തലുകൾ"),
                   "ur": ("حاضری", "پنچ، شفٹیں، درستگیاں")},
    "IT": {"hi": ("आईटी", "लैपटॉप, फ़ोन, ईमेल, ऐप, एक्सेस"), "ar": ("تقنية المعلومات", "الحاسوب والهاتف والبريد والتطبيق والصلاحيات"),
           "mr": ("IT", "लॅपटॉप, फोन, ईमेल, ॲप, ॲक्सेस"),
           "ta": ("IT", "லேப்டாப், போன், மின்னஞ்சல், ஆப், அணுகல்"),
           "te": ("IT", "ల్యాప్‌టాప్, ఫోన్, ఈమెయిల్, యాప్, యాక్సెస్"),
           "kn": ("IT", "ಲ್ಯಾಪ್‌ಟಾಪ್, ಫೋನ್, ಇಮೇಲ್, ಆ್ಯಪ್, ಪ್ರವೇಶ"),
           "bn": ("IT", "ল্যাপটপ, ফোন, ইমেল, অ্যাপ, অ্যাক্সেস"),
           "ml": ("IT", "ലാപ്ടോപ്പ്, ഫോൺ, ഇമെയിൽ, ആപ്പ്, ആക്സസ്"),
           "ur": ("IT", "لیپ ٹاپ، فون، ای میل، ایپ، رسائی")},
    "Admin / facilities": {"hi": ("एडमिन / सुविधाएँ", "कैंटीन, बस, वर्दी, इमारत"),
                           "ar": ("الإدارة والمرافق", "المقصف والمواصلات والزي والمبنى"),
                           "mr": ("ॲडमिन / सुविधा", "कॅन्टीन, बस, गणवेश, इमारत"),
                           "ta": ("நிர்வாகம் / வசதிகள்", "கேன்டீன், போக்குவரத்து, சீருடை, கட்டடம்"),
                           "te": ("అడ్మిన్ / సౌకర్యాలు", "క్యాంటీన్, రవాణా, యూనిఫామ్‌లు, బిల్డింగ్"),
                           "kn": ("ಆಡ್ಮಿನ್ / ಸೌಲಭ್ಯಗಳು", "ಕ್ಯಾಂಟೀನ್, ಸಾರಿಗೆ, ಸಮವಸ್ತ್ರ, ಕಟ್ಟಡ"),
                           "bn": ("অ্যাডমিন / সুবিধা", "ক্যান্টিন, যাতায়াত, ইউনিফর্ম, বিল্ডিং"),
                           "ml": ("അഡ്മിൻ / സൗകര്യങ്ങൾ", "കാന്റീൻ, യാത്ര, യൂണിഫോം, കെട്ടിടം"),
                           "ur": ("ایڈمن / سہولیات", "کینٹین، ٹرانسپورٹ، وردی، عمارت")},
    "Other": {"hi": ("अन्य", "कुछ और"), "ar": ("أخرى", "أي شيء آخر"),
              "mr": ("इतर", "आणखी काहीही"),
              "ta": ("மற்றவை", "வேறு ஏதாவது"),
              "te": ("ఇతరాలు", "ఇంకేదైనా"),
              "kn": ("ಇತರೆ", "ಬೇರೆ ಏನಾದರೂ"),
              "bn": ("অন্যান্য", "অন্য যেকোনো বিষয়"),
              "ml": ("മറ്റുള്ളവ", "മറ്റെന്തെങ്കിലും"),
              "ur": ("دیگر", "کچھ اور")},
    "Grievance (confidential)": {"hi": ("शिकायत (गोपनीय)", "परेशान करना, गलत व्यवहार, सुरक्षा: इसे सिर्फ़ कमेटी देखती है"),
                                 "ar": ("شكوى (سرية)", "التحرش أو المعاملة غير العادلة أو السلامة: تراها اللجنة فقط"),
                                 "mr": ("तक्रार (गोपनीय)", "छळ, अन्यायकारक वागणूक, सुरक्षा: हे फक्त समिती पाहते"),
                                 "ta": ("புகார் (ரகசியம்)",
                                        "துன்புறுத்தல், நியாயமற்ற நடத்தை, பாதுகாப்பு: குழு மட்டுமே பார்க்கும்"),
                                 "te": ("ఫిర్యాదు (గోప్యం)",
                                        "వేధింపులు, అన్యాయమైన ప్రవర్తన, భద్రత: కమిటీ మాత్రమే చూస్తుంది"),
                                 "kn": ("ದೂರು (ಗೋಪ್ಯ)", "ಕಿರುಕುಳ, ಅನ್ಯಾಯದ ವರ್ತನೆ, ಸುರಕ್ಷತೆ: ಸಮಿತಿ ಮಾತ್ರ ನೋಡುತ್ತದೆ"),
                                 "bn": ("অভিযোগ (গোপনীয়)", "হয়রানি, অন্যায় ব্যবহার, নিরাপত্তা: শুধু কমিটি দেখবে"),
                                 "ml": ("പരാതി (രഹസ്യം)",
                                        "ഉപദ്രവം, അന്യായമായ പെരുമാറ്റം, സുരക്ഷ: കമ്മിറ്റി മാത്രമേ ഇത് കാണൂ"),
                                 "ur": ("شکایت (خفیہ)", "ہراسانی، ناانصافی، حفاظت: اسے صرف کمیٹی دیکھتی ہے")},
}
_SEED_DESC = {n: d for n, _i, d, *_ in DEFAULT_CATEGORIES}


def cat_text(c: HelpCategory, lang: str | None) -> tuple[str, str | None]:
    """The category's name and description in the viewer's language (English when there is none)."""
    if lang in LANGS and lang != "en":
        own = ((c.i18n or {}).get(lang) or {})
        if own.get("name"):
            return own["name"], own.get("description") or c.description
        seed = DEFAULT_I18N.get(c.name, {}).get(lang)
        if seed:
            return seed[0], seed[1] if c.description == _SEED_DESC.get(c.name) else c.description
    return c.name, c.description


STOP = set("the and for you your with what how when can does this that from are was have has not but our any about "
           "why who where which will would should could get got need want please hello there here them they its".split())


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _now() -> datetime:
    return datetime.utcnow()


def ensure_defaults(db: Session) -> None:
    if db.query(HelpCategory.id).first() is None:
        for n, i, d, c, r, z, s in DEFAULT_CATEGORIES:
            db.add(HelpCategory(name=n, icon=i, description=d, confidential=c, owners={}, response_minutes=r,
                                resolution_minutes=z, sort=s, is_active=True))
        db.commit()


# ─────────────────────────────────────────────────────────────── working hours

def settings(db: Session) -> dict:
    row = db.get(AppSetting, SETTINGS_KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    return {**DEFAULT_SETTINGS, **{k: v for k, v in saved.items() if k in DEFAULT_SETTINGS}}


def _hm(s: str, field: str) -> time:
    m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", str(s or ""))
    if not m:
        raise _err(field, "As HH:MM, e.g. 09:30")
    return time(int(m.group(1)), int(m.group(2)))


def save_settings(db: Session, values: dict) -> dict:
    cur = settings(db)
    if values.get("days") is not None:
        days = sorted({int(d) for d in values["days"] if str(d).lstrip("-").isdigit() and 0 <= int(d) <= 6})
        if not days:
            raise _err("days", "At least one working day")
        cur["days"] = days
    for k in ("start", "end"):
        if values.get(k) is not None:
            _hm(values[k], k)
            cur[k] = values[k]
    if _hm(cur["end"], "end") <= _hm(cur["start"], "start"):
        raise _err("end", "The day ends after it starts")
    if values.get("close_after_days") is not None:
        n = int(values["close_after_days"])
        if not 1 <= n <= 60:
            raise _err("close_after_days", "1 to 60 days")
        cur["close_after_days"] = n
    row = db.get(AppSetting, SETTINGS_KEY)
    if row is None:
        db.add(AppSetting(key=SETTINGS_KEY, value=json.dumps(cur)))
    else:
        row.value = json.dumps(cur)
    db.commit()
    return cur


class Clock:
    """Working minutes for one site: the working days and hours in its time zone, its holidays skipped."""

    def __init__(self, db: Session, location_id: int | None):
        from app.models.location import Location
        from app.services import location_service
        s = settings(db)
        self.days = set(s["days"])
        self.start, self.end = _hm(s["start"], "start"), _hm(s["end"], "end")
        loc = db.get(Location, location_id) if location_id else None
        self.tz = ZoneInfo((loc.timezone if loc is not None and loc.timezone else None) or location_service.FALLBACK_TIMEZONE)
        from app.models.holiday import Holiday
        self.holidays = {h.date for h in db.query(Holiday).filter(
            (Holiday.location_id.is_(None)) | (Holiday.location_id == location_id))}

    def local(self, utc: datetime) -> datetime:
        return utc.replace(tzinfo=timezone.utc).astimezone(self.tz).replace(tzinfo=None)

    def utc(self, local: datetime) -> datetime:
        return local.replace(tzinfo=self.tz).astimezone(timezone.utc).replace(tzinfo=None)

    def _working(self, d: date) -> bool:
        return d.weekday() in self.days and d not in self.holidays

    def add(self, start_utc: datetime, minutes: float) -> datetime:
        cur = self.local(start_utc)
        left = float(minutes)
        for _ in range(800):
            d = cur.date()
            if self._working(d):
                ws, we = datetime.combine(d, self.start), datetime.combine(d, self.end)
                if cur < ws:
                    cur = ws
                if cur < we:
                    avail = (we - cur).total_seconds() / 60
                    if left <= avail:
                        return self.utc(cur + timedelta(minutes=left))
                    left -= avail
            cur = datetime.combine(d + timedelta(days=1), time(0, 0))
        return self.utc(cur)

    def between(self, a_utc: datetime, b_utc: datetime) -> float:
        if b_utc <= a_utc:
            return 0.0
        a, b = self.local(a_utc), self.local(b_utc)
        total, d = 0.0, a.date()
        while d <= b.date():
            if self._working(d):
                ws, we = datetime.combine(d, self.start), datetime.combine(d, self.end)
                lo, hi = max(ws, a), min(we, b)
                if hi > lo:
                    total += (hi - lo).total_seconds() / 60
            d += timedelta(days=1)
        return total


def add_working(db: Session, location_id: int | None, start_utc: datetime, minutes: float) -> datetime:
    return Clock(db, location_id).add(start_utc, minutes)


def working_between(db: Session, location_id: int | None, a: datetime, b: datetime) -> float:
    return Clock(db, location_id).between(a, b)


# ─────────────────────────────────────────────────────────────── who sees what

def committee_ids(db: Session) -> set[int]:
    return {c.member_id for c in db.query(HelpCommittee)}


def grievance_ids(db: Session) -> set[int]:
    """Who handles a grievance: the committee; with no committee yet, the full Group HR Heads (so it is
    never unreadable). Stage 7."""
    ids = committee_ids(db)
    if ids:
        return ids
    from app.core.permissions import hr_area_allowed
    from app.services import org_scope
    return {e.id for e in db.query(Employee).execution_options(skip_scope=True).filter(
        Employee.role == "admin", Employee.is_active == True)  # noqa: E712
        if hr_area_allowed(e, "hr_roles") and org_scope.is_group_hr(db, e)}


def owners_of(cat: HelpCategory, location_id: int | None) -> list[int]:
    o = cat.owners or {}
    return [int(i) for i in [*(o.get(str(location_id)) or []), *(o.get("all") or [])]]


def _hr_handles(user: Employee) -> bool:
    """HR handles every ticket; Phase 17 C: not a payroll officer (no helpdesk), unless made an owner."""
    from app.core.permissions import hr_area_allowed
    return user.role == "admin" and hr_area_allowed(user, "helpdesk")


def is_handler(db: Session, user: Employee, t: HelpTicket, committee: set[int] | None = None) -> bool:
    """`committee`: grievance_ids() when the caller already has it (a list of tickets)."""
    if t.category.confidential:
        from app.services import case_access
        team = grievance_ids(db) if committee is None else committee
        return user.id in team and user.id != t.employee_id and case_access.may_see(      # §78 C: a restriction
            db, "grievance", t.id, user, set(team) - {t.employee_id})
    return user.id != t.employee_id and (_hr_handles(user) or t.assignee_id == user.id
                                         or user.id in owners_of(t.category, t.location_id))


def can_see(db: Session, user: Employee, t: HelpTicket) -> bool:
    return t.employee_id == user.id or is_handler(db, user, t)


def grievance_team(db: Session, t: HelpTicket) -> set[int]:
    """Who handles this grievance: the committee (not the person who raised it); §78 C: a restriction narrows it."""
    from app.services import case_access
    return case_access.allowed(db, "grievance", t.id, set(grievance_ids(db)) - {t.employee_id})


def _restricted(db: Session, t: HelpTicket) -> bool:
    from app.services import case_access
    return t.category.confidential and case_access.is_restricted(db, "grievance", t.id)


def handlers_for(db: Session, t: HelpTicket) -> list[Employee]:
    if t.category.confidential:
        ids = grievance_team(db, t)
    else:
        ids = set(owners_of(t.category, t.location_id)) | {e.id for e in db.query(Employee).filter(
            Employee.role == "admin", Employee.is_active == True)}  # noqa: E712
    ids.discard(t.employee_id)
    return [e for e in db.query(Employee).filter(Employee.id.in_(ids or [-1]), Employee.is_active == True)]  # noqa: E712


def _first_contacts(db: Session, t: HelpTicket, hr_ids: list[int] | None = None) -> list[int]:
    """Who is told about a new or unassigned ticket: its owners, else HR (grievances: the committee).
    `hr_ids`: the active HR users' ids, when the caller already has them (a loop over many tickets)."""
    team = grievance_team(db, t) if t.category.confidential else None
    if t.assignee_id and (team is None or t.assignee_id in team or not _restricted(db, t)):
        return [t.assignee_id]
    if team is not None:
        return sorted(team)
    owners = [i for i in owners_of(t.category, t.location_id) if i != t.employee_id]
    if hr_ids is None:
        hr_ids = [e.id for e in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True)]  # noqa: E712
    return owners or [i for i in hr_ids if i != t.employee_id]


def _by(t: HelpTicket, user: Employee) -> int | None:
    """Who to name as the sender: nobody for the raiser of an anonymous grievance."""
    return None if t.anonymous and user.id == t.employee_id else user.id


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
    except Exception:  # noqa: BLE001  (a message that can't go out never undoes the action)
        pass


# ─────────────────────────────────────────────────────────────── files

def _sniff(data: bytes) -> str | None:
    for ctype, magics in TYPES.items():
        if any(data.startswith(m) for m in magics):
            return ctype
    return None


def store_files(files: list[tuple[str, bytes]], prefix: str) -> list[dict]:
    if len(files) > MAX_FILES:
        raise _err("files", f"At most {MAX_FILES} files at a time")
    out = []
    for name, data in files:
        if not data:
            continue
        if len(data) > MAX_FILE:
            raise HTTPException(413, f"{name}: over 8 MB. Take the photo again, or send a smaller PDF.")
        ctype = _sniff(data)
        if ctype is None:
            raise HTTPException(415, f"{name}: a photo (JPG, PNG, WebP) or a PDF, please")
        os.makedirs(FILES_DIR, exist_ok=True)
        ext = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}[ctype]
        stored = f"{prefix}-{secrets.token_hex(8)}{ext}"
        from app.services import filestore            # 28 O: encrypted at rest
        filestore.write(os.path.join(FILES_DIR, stored), data)
        out.append({"stored": stored, "name": (name or stored)[:120], "type": ctype, "size": len(data)})
    return out


def file_path(stored: str) -> str:
    return os.path.join(FILES_DIR, os.path.basename(stored))


# ─────────────────────────────────────────────────────────────── tickets

def categories(db: Session, viewer: Employee | None = None, all_: bool = False) -> list[HelpCategory]:
    ensure_defaults(db)
    q = db.query(HelpCategory)
    if not all_:
        q = q.filter(HelpCategory.is_active == True)  # noqa: E712
    rows = q.order_by(HelpCategory.sort, HelpCategory.id).all()
    if viewer is not None and not all_:
        from app.services import org_scope
        ent = org_scope.entity_of(db, viewer)
        rows = [c for c in rows if c.entity_id is None or (ent is not None and c.entity_id == ent.id)]
    return rows


def _number(db: Session) -> str:
    year = _now().year
    prefix = f"HD-{year}-"
    last = (db.query(HelpTicket.number).execution_options(skip_scope=True).filter(HelpTicket.number.like(f"{prefix}%"))
            .order_by(HelpTicket.number.desc()).first())
    n = int(last[0].rsplit("-", 1)[1]) + 1 if last else 1
    return f"{prefix}{n:04d}"


def _event(db: Session, t: HelpTicket, by: Employee | None, text: str) -> None:
    db.add(HelpMessage(ticket_id=t.id, author_id=by.id if by else None, kind="event", body=text))


def _set_sla(db: Session, t: HelpTicket, start: datetime, response: bool = True) -> None:
    c = Clock(db, t.location_id)
    cat = t.category
    if response:
        t.response_due = c.add(start, cat.response_minutes)
        t.response_remind_at = c.add(start, cat.response_minutes * 0.8)
    t.resolution_due = c.add(start, cat.resolution_minutes)
    t.resolution_remind_at = c.add(start, cat.resolution_minutes * 0.8)


SUBJECT_MAX = 150                    # the column's size


def create(db: Session, user: Employee, category_id: int, subject: str, description: str, priority: str = "normal",
           anonymous: bool = False, files: list[tuple[str, bytes]] | None = None) -> HelpTicket:
    ensure_defaults(db)
    cat = db.get(HelpCategory, category_id) if category_id else None
    if cat is None or not cat.is_active or cat not in categories(db, user):
        raise _err("category_id", "Choose what it is about")
    subject, description = (subject or "").strip(), (description or "").strip()
    if len(subject) < 3:
        raise _err("subject", "A few words on what it is about")
    if len(subject) > SUBJECT_MAX:                        # 42: no 1,000-character subjects
        raise _err("subject", f"At most {SUBJECT_MAX} characters")
    if len(description) < 5:
        raise _err("description", "Tell us a little more, so we can help")
    if len(description) > 5000:
        raise _err("description", "At most 5,000 characters")
    if priority not in PRIORITIES:
        raise _err("priority", "Low, normal, high or urgent")
    if priority == "urgent" and user.role != "admin":
        raise _err("priority", "Low, normal or high: HR marks a ticket urgent")
    if anonymous and not cat.confidential:
        raise _err("anonymous", "Only a grievance can be anonymous")
    if open_count := db.query(HelpTicket).filter(HelpTicket.employee_id == user.id, HelpTicket.status.in_(ACTIVE)).count():
        if open_count >= 20:
            raise HTTPException(409, "You have 20 open tickets: close some first")
    return _open(db, user, cat, user.location_id, subject, description, priority, anonymous, files)


def _open(db: Session, user: Employee, cat: HelpCategory, location_id: int | None, subject: str, description: str,
          priority: str = "normal", anonymous: bool = False, files: list[tuple[str, bytes]] | None = None,
          candidate_id: int | None = None) -> HelpTicket:
    """A checked ticket: its number, SLA, files, and the first people told (Phase 5 opens joiners' tickets with it)."""
    t = HelpTicket(number=_number(db), employee_id=user.id, category_id=cat.id, location_id=location_id,
                   subject=subject[:150], description=description, priority=priority, status="open",
                   anonymous=bool(anonymous), candidate_id=candidate_id)
    t.category = cat
    db.add(t)
    db.flush()
    _set_sla(db, t, t.created_at or _now())
    stored = store_files(files or [], f"t{t.id}")
    if stored:
        db.add(HelpMessage(ticket_id=t.id, author_id=user.id, kind="message", body="Attached with the ticket.", files=stored))
    db.commit()
    who = "Someone (anonymous)" if t.anonymous else user.name
    _tell(db, _first_contacts(db, t), f"New ticket {t.number}", f"{who}: {t.subject} ({cat.name})",
          f"/help/tickets/{t.id}", _by(t, user))
    return t


# ─────────────────────────────────────────────────────────────── Phase 5: a joiner's access and devices

def _requester(db: Session, j) -> Employee | None:
    """Who the joiner's ticket is from: their manager, else who started the journey, else who made the offer, else HR."""
    from app.models.candidate import Offer
    from app.services import journeys
    person = j.employee or j.candidate
    ids = [getattr(person, "reporting_manager_id", None), j.created_by]
    if j.candidate_id:
        o = db.query(Offer).filter(Offer.candidate_id == j.candidate_id).order_by(Offer.id.desc()).first()
        ids.append(o.created_by if o else None)
    for i in ids:
        e = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == i).first() if i else None
        if e is not None and e.is_active:
            return e
    return next(iter(journeys.hr_heads(db)), None)


def open_for_joiner(db: Session, task) -> HelpTicket | None:
    """The journey's HelpDesk step: one ticket for the joiner's access and devices, before they are an employee."""
    ensure_defaults(db)
    j = task.journey
    person = j.employee or j.candidate
    cfg = task.config or {}
    cat = db.get(HelpCategory, int(cfg["category_id"])) if cfg.get("category_id") else None
    if cat is None or not cat.is_active:
        cat = (db.query(HelpCategory).filter(HelpCategory.name == "IT", HelpCategory.is_active == True).first()  # noqa: E712
               or db.query(HelpCategory).filter(HelpCategory.is_active == True).order_by(HelpCategory.sort).first())  # noqa: E712
    by = _requester(db, j)
    if person is None or cat is None or by is None:
        return None
    mgr = db.query(Employee).execution_options(skip_scope=True).filter(
        Employee.id == person.reporting_manager_id).first() if getattr(person, "reporting_manager_id", None) else None
    site = getattr(person, "location", None)
    lines = [f"New joiner: {person.name}" + (f", {person.designation}" if person.designation else "")
             + (f" ({person.department})" if person.department else ""),
             f"Joining: {j.anchor_date:%d %b %Y}" + (f" at {site.name}" if site is not None else ""),
             f"Needed by: {task.due_date:%d %b %Y}"]
    lines += [f"Manager: {mgr.name}"] if mgr is not None else []
    lines += [f"Systems: {', '.join(cfg['systems'])}"] if cfg.get("systems") else []
    lines += [f"Devices: {', '.join(cfg['devices'])}"] if cfg.get("devices") else []
    lines += [str(cfg["note"])] if cfg.get("note") else []
    t = _open(db, by, cat, site.id if site is not None else None,
              f"Access and devices for {person.name}, joining {j.anchor_date:%d %b %Y}", "\n".join(lines),
              candidate_id=j.candidate_id)
    task.evidence = {**(task.evidence or {}), "ticket_id": t.id, "ticket_number": t.number, "ticket_status": t.status}
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "helpdesk_ticket_for_joiner", None, {"ticket": t.number, "task_id": task.id, "journey_id": j.id},
               resource_type="help_ticket", resource_id=t.id)
    return t


def open_joiner_tickets(db: Session) -> int:
    """The hourly journeys job: a ticket for each open HelpDesk step that has none yet (outside `journeys.start`,
    which runs inside other transactions)."""
    from app.models.journey import Journey, JourneyTask
    n = 0
    for task in (db.query(JourneyTask).join(Journey).filter(Journey.status == "active", JourneyTask.type == "helpdesk",
                                                            JourneyTask.status == "open").all()):
        if (task.evidence or {}).get("ticket_id"):
            continue
        try:
            n += 1 if open_for_joiner(db, task) is not None else 0
        except Exception:  # noqa: BLE001  (one ticket never stops the rest)
            db.rollback()
            import logging
            logging.getLogger(__name__).exception("joiner ticket for task %s", task.id)
    return n


def _journey_tasks_of(db: Session, t: HelpTicket) -> list:
    from app.models.journey import JourneyTask
    return [x for x in db.query(JourneyTask).filter(JourneyTask.type == "helpdesk", JourneyTask.status != "skipped")
            if (x.evidence or {}).get("ticket_id") == t.id]


def _sync_journey(db: Session, t: HelpTicket) -> None:
    """A joiner's ticket moves its journey step: solved, the step is done; reopened, open again."""
    from app.services import journeys
    for task in _journey_tasks_of(db, t):
        task.evidence = {**(task.evidence or {}), "ticket_status": t.status}
        if t.status == "resolved" and task.status in ("open", "blocked") and task.journey.status == "active":
            journeys.complete(db, task, None, note=f"Ticket {t.number} solved")
        elif t.status == "open" and task.status == "done":
            journeys.reopen(db, task)
        db.commit()


def note_on_joiner_tickets(db: Session, j, text: str, close: bool = False) -> None:
    """The joining day moved, or the joiner is not joining: a note on their open tickets (closed when they are not)."""
    for task in j.tasks:
        tid = (task.evidence or {}).get("ticket_id") if task.type == "helpdesk" else None
        t = db.get(HelpTicket, tid) if tid else None
        if t is None or t.status not in ACTIVE:
            continue
        _event(db, t, None, text)
        if close:
            t.status, t.closed_at, t.paused_at = "closed", _now(), None
    db.commit()


def _unpause(db: Session, t: HelpTicket, now: datetime) -> None:
    if t.paused_at:
        c = Clock(db, t.location_id)
        shift = c.between(t.paused_at, now)
        if shift > 0 and t.resolution_due:
            t.resolution_due = c.add(t.resolution_due, shift)
            if t.resolution_remind_at:
                t.resolution_remind_at = c.add(t.resolution_remind_at, shift)
        t.paused_at = None


def reply(db: Session, user: Employee, t: HelpTicket, body: str, internal: bool = False,
          files: list[tuple[str, bytes]] | None = None) -> HelpMessage:
    body = (body or "").strip()
    if len(body) < 2 and not files:
        raise _err("body", "Write a reply")
    if len(body) > 5000:
        raise _err("body", "At most 5,000 characters")
    mine = user.id == t.employee_id
    handler = is_handler(db, user, t)
    if not (mine or handler):
        raise HTTPException(404, "Ticket not found")
    if internal and not handler:
        raise HTTPException(403, "Only the helpdesk team writes internal notes")
    if t.status in ("resolved", "closed") and not internal:
        raise HTTPException(409, "This ticket is " + t.status + (": reopen it to reply" if mine else ""))
    now = _now()
    stored = store_files(files or [], f"t{t.id}")
    m = HelpMessage(ticket_id=t.id, author_id=user.id, kind="note" if internal else "message", body=body or "(files)",
                    files=stored or None)
    db.add(m)
    link = f"/help/tickets/{t.id}"
    if internal:
        db.commit()
        return m
    if mine:
        if t.status == "waiting":
            _unpause(db, t, now)
            t.status = "in_progress"
        db.commit()
        _tell(db, _first_contacts(db, t), f"Reply on {t.number}",
              f"{'Anonymous' if t.anonymous else user.name}: {body[:120]}", link, _by(t, user))
    else:
        if t.first_response_at is None:
            t.first_response_at = now
            t.response_breached = bool(t.response_due and now > t.response_due)
        if t.status == "open":
            t.status = "in_progress"
        if t.assignee_id is None:
            t.assignee_id = user.id
        db.commit()
        _tell(db, [t.employee_id], f"Reply on your ticket {t.number}", body[:160], link, user.id,
              event="help_reply", params={"number": t.number})
        _whatsapp(db, t.employee, f"there is a reply on your ticket {t.number} ({t.subject[:60]}). Open the app to read it.")
    return m


def assign(db: Session, user: Employee, t: HelpTicket, assignee_id: int | None) -> HelpTicket:
    if not is_handler(db, user, t):
        raise HTTPException(403, "Only the helpdesk team assigns tickets")
    if assignee_id is None:
        t.assignee_id = None
        _event(db, t, user, "Unassigned")
    else:
        ok = {e.id for e in handlers_for(db, t)}
        if assignee_id not in ok:
            raise _err("assignee_id", "Choose someone who handles this category")
        t.assignee_id = assignee_id
        a = db.get(Employee, assignee_id)
        _event(db, t, user, f"Assigned to {a.name}")
        if assignee_id != user.id:
            _tell(db, [assignee_id], f"Ticket {t.number} is yours", f"{t.subject} ({t.category.name})",
                  f"/help/tickets/{t.id}", user.id)
    db.commit()
    return t


PRIORITY_WORDS = {"low": "Low", "normal": "Normal", "high": "High", "urgent": "Urgent"}


def set_priority(db: Session, user: Employee, t: HelpTicket, priority: str) -> HelpTicket:
    """42: the helpdesk team changes how urgent a ticket is (the person picks low, normal or high)."""
    if not is_handler(db, user, t):
        raise HTTPException(403, "Only the helpdesk team changes the priority")
    if priority not in PRIORITIES:
        raise _err("priority", "Low, normal, high or urgent")
    if t.status not in ACTIVE:
        raise HTTPException(409, f"This ticket is {LABELS[t.status].lower()}: reopen it first")
    if t.priority != priority:
        t.priority = priority
        _event(db, t, user, f"Priority changed to {PRIORITY_WORDS[priority]}")
        db.commit()
    return t


LABELS = {"open": "Open", "in_progress": "In progress", "waiting": "Waiting for you", "resolved": "Solved",
          "closed": "Closed"}


def set_status(db: Session, user: Employee, t: HelpTicket, status: str, note: str | None = None) -> HelpTicket:
    now = _now()
    mine = user.id == t.employee_id
    handler = is_handler(db, user, t)
    if not (mine or handler):
        raise HTTPException(404, "Ticket not found")
    if status == "resolved":
        if t.status not in ACTIVE:
            raise HTTPException(409, f"This ticket is {LABELS[t.status].lower()}")
        _unpause(db, t, now)
        t.status, t.resolved_at = "resolved", now
        t.resolution_breached = t.resolution_breached or bool(t.resolution_due and now > t.resolution_due)
        _event(db, t, user, "Marked as solved" + (f": {note.strip()[:300]}" if note and note.strip() else ""))
        db.commit()
        _sync_journey(db, t)                                   # Phase 5: a joiner's step is done
        if not mine:
            _tell(db, [t.employee_id], f"Ticket {t.number} solved", "Tell us how it went (1–5), or reopen it if it isn't.",
                  f"/help/tickets/{t.id}", user.id, event="help_solved", params={"number": t.number})
            _whatsapp(db, t.employee, f"your ticket {t.number} is marked solved. Rate it, or reopen it within "
                                      f"{settings(db)['close_after_days']} days in the app.")
        return t
    if status == "reopen":
        if not (mine or handler):
            raise HTTPException(403, "Only the person who raised it, or the team")
        if t.status != "resolved":
            raise HTTPException(409, "Only a solved ticket can be reopened" + (" (it is closed: raise a new one)" if t.status == "closed" else ""))
        reason = (note or "").strip()
        if mine and len(reason) < 3:
            raise _err("note", "Say what is still wrong")
        t.status, t.resolved_at, t.reopened = "open", None, t.reopened + 1
        t.rating = t.rating_comment = None
        _set_sla(db, t, now, response=False)
        _event(db, t, user, "Reopened" + (f": {reason[:300]}" if reason else ""))
        db.commit()
        _sync_journey(db, t)
        if mine:
            _tell(db, _first_contacts(db, t), f"Ticket {t.number} reopened", reason[:160], f"/help/tickets/{t.id}",
                  _by(t, user))
        return t
    if status == "withdrawn":
        if not mine:
            raise HTTPException(403, "Only the person who raised it")
        if t.status not in ACTIVE:
            raise HTTPException(409, f"This ticket is {LABELS[t.status].lower()}")
        t.status, t.closed_at, t.paused_at = "closed", now, None
        _event(db, t, user, "Withdrawn by the person")
        db.commit()
        _sync_journey(db, t)
        return t
    if not handler:
        raise HTTPException(403, "Only the helpdesk team changes the status")
    if status not in ("in_progress", "waiting"):
        raise _err("status", "In progress, waiting for the person, or solved")
    if t.status not in ACTIVE:
        raise HTTPException(409, f"This ticket is {LABELS[t.status].lower()}: reopen it first")
    if status == "waiting":
        if t.status != "waiting":
            t.paused_at = now
        t.status = "waiting"
        _event(db, t, user, "Waiting for the person's reply" + (f": {note.strip()[:300]}" if note and note.strip() else ""))
        db.commit()
        _sync_journey(db, t)
        _tell(db, [t.employee_id], f"Your reply is needed on {t.number}", (note or t.subject)[:160],
              f"/help/tickets/{t.id}", user.id, event="help_waiting", params={"number": t.number, "note": note})
        return t
    _unpause(db, t, now)
    t.status = "in_progress"
    _event(db, t, user, "In progress")
    db.commit()
    _sync_journey(db, t)
    return t


def rate(db: Session, user: Employee, t: HelpTicket, rating: int, comment: str | None) -> HelpTicket:
    if user.id != t.employee_id:
        raise HTTPException(403, "Only the person who raised it rates it")
    if t.status not in ("resolved", "closed"):
        raise HTTPException(409, "Rate it once it is solved")
    if t.rating is not None:
        raise HTTPException(409, "You have already rated this ticket")
    if not isinstance(rating, int) or not 1 <= rating <= 5:
        raise _err("rating", "1 to 5")
    t.rating, t.rating_comment = rating, (comment or "").strip()[:500] or None
    if t.status == "resolved":
        t.status, t.closed_at = "closed", _now()
    _event(db, t, user, f"Rated {rating} of 5")
    db.commit()
    return t


# ─────────────────────────────────────────────────────────────── reminders, escalation, closing

def run_due(db: Session, now: datetime | None = None) -> dict:
    from app.models.workflow import ApprovalReminder
    now = now or _now()
    done = {(r.kind, r.item_id, r.level) for r in db.query(ApprovalReminder).filter(
        ApprovalReminder.kind.in_(("help_response", "help_resolution")))}
    out = {"reminders": 0, "escalations": 0, "closed": 0}
    rows = db.query(HelpTicket).execution_options(skip_scope=True).filter(HelpTicket.status.in_(ACTIVE)).all()
    for t in rows:
        link = f"/help/tickets/{t.id}"
        checks = []
        if t.first_response_at is None:
            checks.append(("help_response", t.response_remind_at, t.response_due, "a first reply"))
        if t.status != "waiting":
            checks.append(("help_resolution", t.resolution_remind_at, t.resolution_due, "a solution"))
        for kind, remind_at, due, what in checks:
            if remind_at and now >= remind_at and (kind, t.id, 1) not in done and (not due or now < due):
                _tell(db, _first_contacts(db, t), f"{t.number} is near its time limit",
                      f"{t.subject}: {what} is due by {_fmt(db, t, due)}.", link)
                db.add(ApprovalReminder(kind=kind, item_id=t.id, level=1, sent_at=now))
                out["reminders"] += 1
            if due and now >= due and (kind, t.id, 2) not in done:
                if kind == "help_response":
                    t.response_breached = True
                else:
                    t.resolution_breached = True
                targets = set(_first_contacts(db, t))
                if t.category.confidential:
                    targets |= grievance_team(db, t)             # a grievance never goes to HR at large
                else:
                    a = db.get(Employee, t.assignee_id) if t.assignee_id else None
                    if a is not None and a.reporting_manager_id:
                        targets.add(a.reporting_manager_id)
                    targets |= {e.id for e in db.query(Employee).filter(Employee.role == "admin",
                                                                        Employee.is_active == True)}  # noqa: E712
                targets.discard(t.employee_id)
                _tell(db, targets, f"{t.number} missed its time limit",
                      f"{t.subject} ({t.category.name}): {what} was due by {_fmt(db, t, due)}.", link)
                db.add(ApprovalReminder(kind=kind, item_id=t.id, level=2, sent_at=now))
                out["escalations"] += 1
    days = int(settings(db)["close_after_days"])
    for t in db.query(HelpTicket).execution_options(skip_scope=True).filter(
            HelpTicket.status == "resolved", HelpTicket.resolved_at < now - timedelta(days=days)):
        t.status, t.closed_at = "closed", now
        _event(db, t, None, f"Closed: no reply in {days} days")
        out["closed"] += 1
    db.commit()
    return out


def _fmt(db: Session, t: HelpTicket, utc: datetime | None) -> str:
    if utc is None:
        return "-"
    return f"{Clock(db, t.location_id).local(utc):%d %b %H:%M}"


# ─────────────────────────────────────────────────────────────── articles and the AI suggestion

def _words(text: str) -> list[str]:
    return [w for w in re.findall(rf"[a-z0-9{LETTERS}]+", (text or "").lower()) if len(w) >= 3 and w not in STOP]


def search(db: Session, q: str, limit: int = 3, user: Employee | None = None) -> list[dict]:
    """Published help articles and active HR policies, by the words they share with the question.
    `user`: only the policies they may read (the audience, HR-only security policies), as on HR Policies."""
    from app.models.hr_policy import HRPolicy
    from app.services import vault
    words = set(_words(q))
    if not words:
        return []
    scored = []
    for a in db.query(HelpArticle).filter(HelpArticle.status == "published"):
        tw, bw = _words(a.title), _words(a.body)
        s = 3 * sum(1 for w in words if w in tw) + sum(1 for w in words if w in bw)
        if s:
            scored.append((s, {"kind": "article", "id": a.id, "title": a.title, "snippet": _snippet(a.body, words),
                               "url": f"/help/articles/{a.id}", "text": a.body}))
    for p in db.query(HRPolicy).filter(HRPolicy.is_active == True, HRPolicy.published_at.isnot(None)):  # noqa: E712
        if user is None or (user.role != "admin" and ((p.audience or {}).get("access_only")
                                                       or not vault._audience_ok(db, p, user))):
            continue
        tw, bw = _words(p.policy_name), _words(p.description)
        s = 3 * sum(1 for w in words if w in tw) + sum(1 for w in words if w in bw)
        if s:
            scored.append((s, {"kind": "policy", "id": p.id, "title": p.policy_name, "snippet": _snippet(p.description, words),
                               "url": "/hr-policies", "text": p.description}))
    scored.sort(key=lambda x: -x[0])
    top = scored[0][0] if scored else 0
    # a text that shares only a stray word ("working" in "not working") is noise next to a real match
    return [r for s, r in scored[:limit] if s >= 0.6 * top]


def _snippet(text: str, words: set[str], n: int = 180) -> str:
    t = re.sub(r"\s+", " ", text or "").strip()
    low = t.lower()
    pos = min((low.find(w) for w in words if low.find(w) >= 0), default=0)
    start = max(0, pos - 40)
    return ("…" if start else "") + t[start:start + n] + ("…" if start + n < len(t) else "")


def suggest(db: Session, user: Employee, q: str, category_id: int | None = None, use_ai: bool = True) -> dict:
    q = (q or "").strip()[:300]
    cat = db.get(HelpCategory, category_id) if category_id else None
    results = search(db, q, user=user)
    out = {"results": [{k: v for k, v in r.items() if k != "text"} for r in results], "answer": None, "ai": "off"}
    if cat is not None and cat.confidential:
        out["ai"] = "skipped"                     # a grievance's words never go to the AI server
        return out
    if not use_ai or not results:
        out["ai"] = "none" if use_ai else "off"
        return out
    from app.services import llm_service
    sources = "\n\n".join(f"[{i + 1}] {r['title']}\n{r['text'][:1500]}" for i, r in enumerate(results))
    messages = [{"role": "system", "content": (
        "You help employees with HR questions using ONLY the company texts given. Answer in 2-3 short, plain "
        "sentences in the language of the question. If the texts do not answer it, reply exactly: NO_ANSWER. "
        "Do not invent rules, numbers or names. End with the number of the text you used, like [1].")},
        {"role": "user", "content": f"Company texts:\n{sources}\n\nQuestion: {q}"}]
    try:
        r = llm_service.complete(db, messages=messages, max_tokens=220, timeout=AI_TIMEOUT)
        text = ((r.choices[0].message.content if r and r.choices else "") or "").strip()
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
        if not text or "NO_ANSWER" in text:
            out["ai"] = "no_answer"
        else:
            out["answer"], out["ai"] = text[:800], "ok"
    except Exception as e:  # noqa: BLE001  (slow or away: the matches are still shown)
        out["ai"] = "timeout" if "timeout" in type(e).__name__.lower() or "timed out" in str(e).lower() else "unavailable"
    return out


def deflect(db: Session, user: Employee, q: str, article_ids: list[int], category_id: int | None, helped: bool) -> None:
    db.add(HelpDeflection(person_id=user.id, query=(q or "").strip()[:200] or "-", articles=article_ids or None,
                          category_id=category_id, helped=bool(helped)))
    for a in db.query(HelpArticle).filter(HelpArticle.id.in_(article_ids or [-1])):
        if helped:
            a.helpful += 1
        else:
            a.not_helpful += 1
    db.commit()


def save_article(db: Session, user: Employee, a: HelpArticle | None, d: dict) -> HelpArticle:
    title, body = str(d.get("title") or "").strip(), str(d.get("body") or "").strip()
    if len(title) < 3:
        raise _err("title", "A clear title, like a question people ask")
    if len(body) < 10:
        raise _err("body", "The answer, in a few lines at least")
    if len(body) > 20000:
        raise _err("body", "At most 20,000 characters")
    status = d.get("status") or "draft"
    if status not in ("draft", "published"):
        raise _err("status", "Draft or published")
    cid = d.get("category_id")
    if cid and db.get(HelpCategory, cid) is None:
        raise _err("category_id", "Not a category")
    if a is None:
        a = HelpArticle(created_by=user.id)
        db.add(a)
    a.title, a.body, a.status, a.category_id = title[:150], body, status, cid or None
    db.commit()
    return a


# ─────────────────────────────────────────────────────────────── views

def _iso(d) -> str | None:
    return (d.isoformat() + "Z") if d else None


def _person(e: Employee | None) -> dict | None:
    return {"id": e.id, "name": e.name, "employee_code": e.employee_code, "department": e.department} if e else None


def _joiner_box(db: Session, t: HelpTicket) -> dict | None:
    from app.models.candidate import Candidate
    c = db.query(Candidate).execution_options(skip_scope=True).filter(Candidate.id == t.candidate_id).first()
    if c is None:
        return None
    tasks = _journey_tasks_of(db, t)
    return {"candidate_id": c.id, "employee_id": c.employee_id, "name": c.name, "designation": c.designation,
            "department": c.department, "site": c.location.name if c.location is not None else None,
            "joining_date": c.joining_date.isoformat() if c.joining_date else None,
            "needed_by": tasks[0].due_date.isoformat() if tasks else None}


def ticket_view(db: Session, t: HelpTicket, viewer: Employee, full: bool = True) -> dict:
    mine = viewer.id == t.employee_id
    handler = is_handler(db, viewer, t)
    now = _now()
    hide_name = t.anonymous and not mine
    out = {"id": t.id, "number": t.number, "subject": t.subject, "status": t.status, "status_label": LABELS[t.status],
           "priority": t.priority, "category": {"id": t.category.id, "icon": t.category.icon,
                                                "name": t.category.name if handler else cat_text(t.category, viewer.language)[0],
                                                "confidential": t.category.confidential},
           "employee": None if hide_name else _person(t.employee), "anonymous": t.anonymous,
           "assignee": _person(t.assignee), "location_id": t.location_id,
           "created_at": _iso(t.created_at), "updated_at": _iso(t.updated_at),
           "first_response_at": _iso(t.first_response_at), "resolved_at": _iso(t.resolved_at), "closed_at": _iso(t.closed_at),
           "response_due": _iso(t.response_due), "resolution_due": _iso(t.resolution_due),
           "paused": bool(t.paused_at), "rating": t.rating, "rating_comment": t.rating_comment, "reopened": t.reopened,
           "response_breached": bool(t.response_breached or (t.first_response_at is None and t.response_due and now > t.response_due
                                                             and t.status in ACTIVE)),
           "resolution_breached": bool(t.resolution_breached or (t.status in ("open", "in_progress") and t.resolution_due
                                                                 and now > t.resolution_due))}
    if t.candidate_id and handler:                             # Phase 5: a joiner's access and devices
        out["joiner"] = _joiner_box(db, t)
    if handler and t.category.confidential:                    # §78 C: for the people named on it
        out["restricted"] = _restricted(db, t)
    out["breaching_soon"] = bool(t.status in ("open", "in_progress") and not out["resolution_breached"] and (
        (t.first_response_at is None and t.response_remind_at and now >= t.response_remind_at)
        or (t.resolution_remind_at and now >= t.resolution_remind_at)))
    if not full:
        return out
    msgs = []
    for m in t.messages:
        if m.kind == "note" and not handler:
            continue
        author_hidden = hide_name and m.author_id == t.employee_id
        msgs.append({"id": m.id, "kind": m.kind, "body": m.body, "created_at": _iso(m.created_at),
                     "author": None if author_hidden else _person(m.author), "from_person": m.author_id == t.employee_id,
                     "files": [{"name": f["name"], "type": f["type"], "size": f["size"],
                                "url": f"/api/help/files/{m.id}/{i}"} for i, f in enumerate(m.files or [])]})
    close_days = int(settings(db)["close_after_days"])
    out.update(description=t.description, messages=msgs, rating_comment=t.rating_comment,
               handlers=[_person(e) for e in handlers_for(db, t)] if handler else [],
               can={"reply": t.status in ACTIVE and (mine or handler), "note": handler and t.status != "closed",
                    "assign": handler and t.status in ACTIVE, "status": handler and t.status in ACTIVE,
                    "priority": handler and t.status in ACTIVE,
                    "solve": (mine or handler) and t.status in ACTIVE,
                    "reopen": t.status == "resolved" and (mine or handler),
                    "withdraw": mine and t.status in ACTIVE,
                    "rate": mine and t.status in ("resolved", "closed") and t.rating is None},
               closes_on=_iso(t.resolved_at + timedelta(days=close_days)) if t.status == "resolved" and t.resolved_at else None)
    return out


def article_view(a: HelpArticle, full: bool = True) -> dict:
    out = {"id": a.id, "title": a.title, "category_id": a.category_id, "status": a.status, "views": a.views,
           "helpful": a.helpful, "not_helpful": a.not_helpful, "updated_at": _iso(a.updated_at)}
    if full:
        out["body"] = a.body
    else:
        out["snippet"] = re.sub(r"\s+", " ", a.body or "")[:160]
    return out


def category_view(c: HelpCategory, with_owners: bool = False, lang: str | None = None) -> dict:
    name, desc = cat_text(c, lang)
    out = {"id": c.id, "name": name, "icon": c.icon, "description": desc, "confidential": c.confidential,
           "response_hours": round(c.response_minutes / 60, 2), "resolution_hours": round(c.resolution_minutes / 60, 2),
           "is_active": c.is_active, "entity_id": c.entity_id, "sort": c.sort}
    if with_owners:
        out["owners"] = c.owners or {}
        out["i18n"] = c.i18n or {}
    return out


# ─────────────────────────────────────────────────────────────── reports and the inbox

def report(db: Session, start: date, end: date, viewer: Employee) -> dict:
    lo, hi = datetime.combine(start, time(0, 0)), datetime.combine(end + timedelta(days=1), time(0, 0))
    rows = db.query(HelpTicket).filter(HelpTicket.created_at >= lo, HelpTicket.created_at < hi).all()
    groups: dict[int, dict] = {}
    for t in rows:
        g = groups.setdefault(t.category_id, {"category": t.category.name, "confidential": t.category.confidential,
                                              "tickets": 0, "open": 0, "responded": 0, "response_met": 0, "resolved": 0,
                                              "resolution_met": 0, "hours": 0.0, "ratings": []})
        g["tickets"] += 1
        if t.status in ACTIVE:
            g["open"] += 1
        if t.first_response_at:
            g["responded"] += 1
            g["response_met"] += 0 if t.response_breached else 1
        if t.resolved_at:
            g["resolved"] += 1
            g["resolution_met"] += 0 if t.resolution_breached else 1
            g["hours"] += (t.resolved_at - t.created_at).total_seconds() / 3600
        if t.rating:
            g["ratings"].append(t.rating)
    out = []
    for g in groups.values():
        out.append({"category": g["category"], "confidential": g["confidential"], "tickets": g["tickets"], "open": g["open"],
                    "response_met_pct": round(100 * g["response_met"] / g["responded"]) if g["responded"] else None,
                    "resolution_met_pct": round(100 * g["resolution_met"] / g["resolved"]) if g["resolved"] else None,
                    "avg_resolution_hours": round(g["hours"] / g["resolved"], 1) if g["resolved"] else None,
                    "avg_rating": round(sum(g["ratings"]) / len(g["ratings"]), 1) if g["ratings"] else None,
                    "ratings": len(g["ratings"])})
    defl = db.query(HelpDeflection).filter(HelpDeflection.created_at >= lo, HelpDeflection.created_at < hi).all()
    return {"start": start.isoformat(), "end": end.isoformat(), "rows": sorted(out, key=lambda r: -r["tickets"]),
            "tickets": len(rows), "answered_by_articles": sum(1 for d in defl if d.helped),
            "suggestions_shown": len(defl)}


def queue(db: Session, user: Employee, statuses: set[str] | None = None, category_id: int | None = None,
          assigned: str = "any", limit: int = 1000) -> list[HelpTicket]:
    """The tickets this person handles (not their own), newest first; filtered in SQL before the limit."""
    committee = grievance_ids(db)
    q = (db.query(HelpTicket).options(selectinload(HelpTicket.employee), selectinload(HelpTicket.assignee),
                                      selectinload(HelpTicket.category))
         .filter(HelpTicket.employee_id != user.id))
    if statuses:
        q = q.filter(HelpTicket.status.in_(statuses))
    if category_id:
        q = q.filter(HelpTicket.category_id == category_id)
    if assigned == "me":
        q = q.filter(HelpTicket.assignee_id == user.id)
    elif assigned == "unassigned":
        q = q.filter(HelpTicket.assignee_id.is_(None))
    cats = db.query(HelpCategory).all()
    secret = [c.id for c in cats if c.confidential]
    mine = [c.id for c in cats if not c.confidential and user.id in {int(i) for ids in (c.owners or {}).values()
                                                                      for i in ids or []}]
    if _hr_handles(user):
        allowed = HelpTicket.category_id.notin_(secret or [-1])
    else:
        allowed = or_(HelpTicket.category_id.in_(mine or [-1]),
                      and_(HelpTicket.assignee_id == user.id, HelpTicket.category_id.notin_(secret or [-1])))
    if user.id in committee:
        allowed = or_(allowed, HelpTicket.category_id.in_(secret or [-1]))
    rows = q.filter(allowed).order_by(HelpTicket.updated_at.desc()).limit(limit).all()
    return [t for t in rows if is_handler(db, user, t, committee)]


def inbox_items(db: Session, user: Employee) -> list[dict]:
    from app.services.inbox import _iso as iso
    out = []
    hr_ids = [e.id for e in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True)]  # noqa: E712
    clocks: dict = {}                    # one Clock (settings + holidays) per site, not per ticket

    def fmt(t: HelpTicket, utc: datetime | None) -> str:
        if utc is None:
            return "-"
        if t.location_id not in clocks:
            clocks[t.location_id] = Clock(db, t.location_id)
        return f"{clocks[t.location_id].local(utc):%d %b %H:%M}"

    # Stage 4: only open tickets that are mine or nobody's, in SQL (the full queue stops at 1,000 of every
    # status, so an open ticket could fall off); then the same checks as the queue
    waiting = (db.query(HelpTicket).options(selectinload(HelpTicket.employee), selectinload(HelpTicket.assignee))
               .filter(HelpTicket.employee_id != user.id, HelpTicket.status.in_(("open", "in_progress")),
                       or_(HelpTicket.assignee_id == user.id, HelpTicket.assignee_id.is_(None)))
               .order_by(HelpTicket.updated_at.desc()).limit(1000).all())
    for t in waiting:
        if not is_handler(db, user, t):
            continue
        mine = t.assignee_id == user.id
        if not mine and not (t.assignee_id is None and user.id in _first_contacts(db, t, hr_ids)):
            continue
        v = ticket_view(db, t, user, full=False)
        due = t.response_due if t.first_response_at is None else t.resolution_due
        out.append({"kind": "help", "id": t.id, "title": f"{t.number}: {t.subject}",
                    "subtitle": " · ".join(x for x in (t.category.name, "assigned to you" if mine else "not assigned",
                                                       f"due {fmt(t, due)}", "time limit missed"
                                                       if v["response_breached"] or v["resolution_breached"] else "") if x),
                    "employee": None if t.anonymous else {"id": t.employee.id, "name": t.employee.name,
                                                          "employee_code": t.employee.employee_code},
                    "created_at": iso(t.created_at), "overdue": bool(v["response_breached"] or v["resolution_breached"]),
                    "link": f"/help/tickets/{t.id}", "actions": []})
    for t in db.query(HelpTicket).filter(HelpTicket.employee_id == user.id, HelpTicket.status == "waiting"):
        out.append({"kind": "help", "id": t.id, "title": f"Your reply is needed: {t.number}", "subtitle": t.subject,
                    "employee": None, "created_at": iso(t.paused_at or t.updated_at), "overdue": False,
                    "link": f"/help/tickets/{t.id}", "actions": []})
    return out
