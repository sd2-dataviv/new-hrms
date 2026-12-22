"""OTP sign-in and "Forgot password" (roadmap §17).

  settings_of / save_settings     app_settings "otp_settings": code sign-in on/off, forgot password
                                  on/off, the channels in order, optional site / entity limits
  send(db, login, purpose, req)   a 6-digit code to the phone (WhatsApp, then SMS) or the email
  verify(...)                     the right code: one person, the people of a shared phone to choose
                                  from, or (HR resetting) "the authenticator code is needed"
  choose(...)                     a shared phone: the person picked
  reset_password(...)             the new password, with the signed reset token from verify / choose
  today / data_check              HR's screen: codes sent today; people who can't use codes

The rules (the user's decisions, roadmap §17):
- employees and managers may sign in with a code, HR (role admin) never: HR keeps password +
  authenticator. HR may reset a forgotten password with a code AND their authenticator (or a
  recovery code); HR without two-step sign-in asks another HR person.
- the same answer whether or not the login belongs to anyone: a code row is written either way
  (nobody can use it when it matched nobody), so the 60 s gap and the hourly limits behave alike.
  Who may not use codes (HR for sign-in, SCIM-blocked, SSO-only, turned off, outside the sites,
  over their own hourly limit) is skipped silently at send; after a right code the reason is told.
- a code works 5 minutes, 5 wrong tries, once; stored as an HMAC and compared in constant time.
  A new code only after 60 s; 5 an hour per login typed and per person, 20 an hour per network
  address. Wrong codes count towards the person's lockout like wrong passwords.

Roadmap 18 (two-step choices, official accounts, verified email):
- every code goes to ALL the person's usable channels at once (email AND phone; on the phone WhatsApp
  AND SMS with the same code, roadmap 19), the email its own code,
  so a right code says which address the person has; HR can switch back to the first that works
  ("deliver_to": all / first).
- the same machinery sends the 2-step code (purpose "mfa"), the code that verifies my email / phone
  ("verify") and the code that proves a new account's email ("register").
- verified addresses: a right code marks the address it went to as verified (employees.*_verified_at;
  cleared when the address changes). Which addresses get a code:
    mfa       only verified ones (it is a second factor);
    verify    the one being verified (that is its point), register: the email typed;
    login / reset (17)   the verified ones; while a person has NO verified address yet (everyone
              before this release, a worker HR just added, a phone HR just changed), the addresses
              on record, as in 17 ("on trust"; the first right code verifies one).
- an email typed for a code (sign-in / reset) must be on the allowed email domains, else the same
  "if this account exists" answer and nothing is sent.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import threading
from datetime import datetime, timedelta

from fastapi import HTTPException, Request
import jwt
from jwt import PyJWTError as JWTError
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.app_setting import AppSetting
from app.models.employee import Employee
from app.models.login_code import LoginCode

SETTINGS_KEY = "otp_settings"
CHANNELS = ("whatsapp", "sms", "email")
PURPOSES = ("login", "reset")                       # the public /auth/code/* ones
DELIVER = ("all", "first")                          # roadmap 18 B
TTL = timedelta(minutes=5)
GAP = 60                      # seconds before a new code for the same login
PER_LOGIN_HOUR = 5            # codes an hour for one login typed
PER_PERSON_HOUR = 5           # ... and for one person, whatever they typed
PER_IP_HOUR = 20              # ... and from one network address
MAX_TRIES = 5                 # wrong tries per code
TOKEN_MINUTES = 10            # the choice token (shared phone) and the reset token
LIST_MAX = 100                # HR's data-check lists

HR_ASK_OTHER = "Ask another HR person to reset your password."
WRONG = "That code is not right, or it has run out. Ask for a new code."


def _now() -> datetime:
    return datetime.utcnow()


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


# ─────────────────────────────────────────────────────────────── settings

def _defaults() -> dict:
    return {"enabled": False, "reset_enabled": False, "channels": list(CHANNELS),
            "location_ids": [], "entity_ids": [], "deliver_to": "all"}


def settings_of(db: Session) -> dict:
    out = _defaults()
    row = db.get(AppSetting, SETTINGS_KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    for k, v in (saved or {}).items():
        if k in out:
            out[k] = v
    return out


def save_settings(db: Session, changes: dict) -> dict:
    cur = settings_of(db)
    for k, v in changes.items():
        if k not in cur or v is None:
            continue
        if k in ("enabled", "reset_enabled"):
            cur[k] = bool(v)
        elif k == "deliver_to":
            if v not in DELIVER:
                raise _err("deliver_to", "all (every channel at once) or first (the first that works)")
            cur[k] = v
        elif k == "channels":
            chans = []
            for c in v:
                c = str(c).strip().lower()
                if c not in CHANNELS:
                    raise _err("channels", f"Unknown channel: {c}. Use whatsapp, sms or email.")
                if c not in chans:
                    chans.append(c)
            cur[k] = chans
        else:                                            # location_ids / entity_ids
            try:
                cur[k] = sorted({int(x) for x in v})
            except (TypeError, ValueError):
                raise _err(k, "Give a list of ids")
    if (cur["enabled"] or cur["reset_enabled"]) and not cur["channels"]:
        raise _err("channels", "Choose at least one way to send the codes")
    row = db.get(AppSetting, SETTINGS_KEY)
    if row is None:
        db.add(AppSetting(key=SETTINGS_KEY, value=json.dumps(cur)))
    else:
        row.value = json.dumps(cur)
    db.commit()
    return cur


def login_enabled(db: Session) -> bool:
    return bool(settings_of(db)["enabled"]) and not settings.hr_only


def reset_enabled(db: Session) -> bool:
    return bool(settings_of(db)["reset_enabled"])


# ─────────────────────────────────────────────────────────────── who is it

def normalise(login: str) -> tuple[str, str]:
    """(kind, key): kind email / number (a phone, or an all-digit employee code) / code."""
    s = (login or "").strip()
    if "@" in s:
        return "email", s.lower()[:120]
    compact = re.sub(r"[\s\-().]", "", s)
    if compact.startswith("00"):
        compact = "+" + compact[2:]
    if re.fullmatch(r"\+?\d{7,15}", compact):
        return "number", compact
    return "code", s.upper()[:120]


def _country(db: Session, emp: Employee) -> str | None:
    from app.services import org_scope
    ent = org_scope.entity_of(db, emp)
    return ent.country if ent else None


def phone_of(db: Session, emp: Employee) -> str | None:
    from app.services import messaging
    return messaging.e164(emp.phone, _country(db, emp)) if emp.phone else None


def _people_q(db: Session):
    return db.query(Employee).execution_options(skip_scope=True)


def lookup(db: Session, login: str) -> tuple[str, str, list[Employee], str | None]:
    """(key, via, people, phone): who the login names. `via` is email / code / phone; `phone` is the
    E.164 number typed (via phone), for which several people may come back (a shared phone)."""
    from app.services import messaging
    kind, key = normalise(login)
    if kind == "email":
        emp = _people_q(db).filter(func.lower(Employee.email) == key).first()
        return key, "email", [emp] if emp else [], None
    emp = _people_q(db).filter(Employee.employee_code == key.upper()).first()
    if emp is not None:
        return key, "code", [emp], None
    if kind != "number":
        return key, "code", [], None
    digits = key.lstrip("+")
    found: dict[str, list[Employee]] = {}
    for cand in _people_q(db).filter(Employee.phone.like(f"%{digits[-7:]}"), Employee.is_active == True)  \
            .order_by(Employee.id).all():                                                     # noqa: E712
        country = _country(db, cand)
        mine, typed = messaging.e164(cand.phone, country), messaging.e164(key, country)
        if mine and mine == typed:
            found.setdefault(mine, []).append(cand)
    if not found:
        return key, "phone", [], None
    phone = next(iter(found))           # the same local digits in two countries: the first person's
    return key, "phone", found[phone], phone


def _in_limits(db: Session, emp: Employee, cfg: dict) -> bool:
    locs, ents = set(cfg.get("location_ids") or []), set(cfg.get("entity_ids") or [])
    if not locs and not ents:
        return True
    from app.services import location_service, org_scope
    if locs:
        loc = location_service.location_for(db, emp)
        if loc is None or loc.id not in locs:
            return False
    if ents:
        ent = org_scope.entity_of(db, emp)
        if ent is None or ent.id not in ents:
            return False
    return True


def refusal(db: Session, emp: Employee, purpose: str, cfg: dict | None = None) -> tuple[str, int, str] | None:
    """(reason, status, text) when this person may not use a code for `purpose`, else None.
    The same guards as a password sign-in: the account state, the portal mode, the SCIM block and
    "SSO users don't use passwords"; plus no code sign-in for HR and the HR's site / entity limits."""
    from app.services import exits, sso
    cfg = cfg or settings_of(db)
    alumni = not emp.is_active and exits.is_alumni(db, emp)
    if emp.access_requested_at is not None and not emp.is_active and not alumni:
        return "access_pending", 403, "Your access request is waiting for approval by an HR Head."
    if not emp.is_active and not alumni:
        return "account_disabled", 403, "Account is disabled"
    if purpose == "login" and emp.role == "admin":
        return "hr_code_sign_in", 403, "HR accounts sign in with their password and two-step sign-in."
    if settings.hr_only and emp.role != "admin":
        from app.core.dependencies import portal_access_error
        return "portal_hr_only", 403, portal_access_error(emp) or "No portal access"
    if sso.sign_in_blocked(db, emp):
        return "scim_blocked", 403, "Your account was turned off by your company's identity provider. Ask HR."
    if sso.password_login_blocked(db, emp):
        return "password_sign_in_off", 403, "Sign in with your company account (single sign-on) on this page."
    from app.services.company_profile import signin_refuses
    if purpose == "login" and signin_refuses(db, emp, "otp"):          # 53: the company's sign-in ways
        return "company_codes_off", 403, "Your company does not use sign-in codes. Sign in with your password."
    if not _in_limits(db, emp, cfg):
        return "outside_limits", 403, ("Codes are not used for your site. Sign in with your password, or ask HR."
                                       if purpose == "login" else "Ask HR to reset your password.")
    return None


# ─────────────────────────────────────────────────────────────── codes

def _hash(purpose: str, key: str, code: str) -> str:
    secret = hashlib.sha256(f"hrms-login-code:{settings.SECRET_KEY}".encode()).digest()
    return hmac.new(secret, f"{purpose}:{key}:{code}".encode(), hashlib.sha256).hexdigest()


def _since(seconds: int) -> datetime:
    return _now() - timedelta(seconds=seconds)


def _too_many(text: str, retry_after: int) -> HTTPException:
    return HTTPException(429, text, headers={"Retry-After": str(max(1, int(retry_after)))})


def _ip(request: Request | None) -> str | None:
    from app.services.login_security import client_ip
    return client_ip(request)


def _email(to: str, subject: str, html: str) -> None:
    """The code by email, off the request thread (never raises; SMTP not set up = skipped)."""
    def work():
        try:
            from app.services.alert_service import _send_email
            _send_email(to, subject, html)
        except Exception as err:          # noqa: BLE001
            print(f"[CODES] email not sent: {err}")
    threading.Thread(target=work, daemon=True, name="code-email").start()


SUBJECTS = {
    "en": {"login_code": "Your sign-in code", "reset_code": "Your password reset code",
           "password_changed": "Your password was changed", "mfa": "Your sign-in code",
           "verify": "Confirm your email address", "register": "Confirm your email to create your account"},
    "hi": {"login_code": "आपका साइन इन कोड", "reset_code": "पासवर्ड बदलने का कोड",
           "password_changed": "आपका पासवर्ड बदल दिया गया", "mfa": "आपका साइन इन कोड",
           "verify": "अपना ईमेल पक्का करें", "register": "खाता बनाने के लिए अपना ईमेल पक्का करें"},
    "ar": {"login_code": "رمز تسجيل الدخول", "reset_code": "رمز إعادة تعيين كلمة المرور",
           "password_changed": "تم تغيير كلمة المرور", "mfa": "رمز تسجيل الدخول",
           "verify": "تأكيد بريدك الإلكتروني", "register": "أكّد بريدك الإلكتروني لإنشاء حسابك"},
    "mr": {
        "login_code": "तुमचा साइन इन कोड",
        "reset_code": "पासवर्ड बदलण्याचा कोड",
        "password_changed": "तुमचा पासवर्ड बदलला आहे",
        "mfa": "तुमचा साइन इन कोड",
        "verify": "तुमचा ईमेल पत्ता पडताळा",
        "register": "खाते तयार करण्यासाठी तुमचा ईमेल पडताळा",
    },
    "ta": {
        "login_code": "உங்கள் உள்நுழைவுக் கோடு",
        "reset_code": "உங்கள் கடவுச்சொல் மாற்றக் கோடு",
        "password_changed": "உங்கள் கடவுச்சொல் மாற்றப்பட்டது",
        "mfa": "உங்கள் உள்நுழைவுக் கோடு",
        "verify": "உங்கள் மின்னஞ்சல் முகவரியை உறுதிசெய்யவும்",
        "register": "கணக்கை உருவாக்க உங்கள் மின்னஞ்சலை உறுதிசெய்யவும்",
    },
    "te": {
        "login_code": "మీ సైన్-ఇన్ కోడ్",
        "reset_code": "మీ పాస్‌వర్డ్ రీసెట్ కోడ్",
        "password_changed": "మీ పాస్‌వర్డ్ మార్చబడింది",
        "mfa": "మీ సైన్-ఇన్ కోడ్",
        "verify": "మీ ఈమెయిల్ చిరునామాను నిర్ధారించండి",
        "register": "మీ ఖాతా తెరవడానికి మీ ఈమెయిల్‌ను నిర్ధారించండి",
    },
    "kn": {
        "login_code": "ನಿಮ್ಮ ಸೈನ್ ಇನ್ ಕೋಡ್",
        "reset_code": "ನಿಮ್ಮ ಪಾಸ್‌ವರ್ಡ್ ರೀಸೆಟ್ ಕೋಡ್",
        "password_changed": "ನಿಮ್ಮ ಪಾಸ್‌ವರ್ಡ್ ಬದಲಾಗಿದೆ",
        "mfa": "ನಿಮ್ಮ ಸೈನ್ ಇನ್ ಕೋಡ್",
        "verify": "ನಿಮ್ಮ ಇಮೇಲ್ ವಿಳಾಸ ದೃಢೀಕರಿಸಿ",
        "register": "ನಿಮ್ಮ ಖಾತೆ ರಚಿಸಲು ನಿಮ್ಮ ಇಮೇಲ್ ದೃಢೀಕರಿಸಿ",
    },
    "bn": {
        "login_code": "আপনার সাইন-ইন কোড",
        "reset_code": "আপনার পাসওয়ার্ড রিসেট কোড",
        "password_changed": "আপনার পাসওয়ার্ড বদলানো হয়েছে",
        "mfa": "আপনার সাইন-ইন কোড",
        "verify": "আপনার ইমেল ঠিকানা নিশ্চিত করুন",
        "register": "অ্যাকাউন্ট তৈরি করতে আপনার ইমেল নিশ্চিত করুন",
    },
    "ml": {
        "login_code": "നിങ്ങളുടെ സൈൻ ഇൻ കോഡ്",
        "reset_code": "പാസ്‌വേഡ് മാറ്റാനുള്ള കോഡ്",
        "password_changed": "നിങ്ങളുടെ പാസ്‌വേഡ് മാറ്റി",
        "mfa": "നിങ്ങളുടെ സൈൻ ഇൻ കോഡ്",
        "verify": "നിങ്ങളുടെ ഇമെയിൽ വിലാസം ഉറപ്പാക്കൂ",
        "register": "അക്കൗണ്ട് തുടങ്ങാൻ നിങ്ങളുടെ ഇമെയിൽ ഉറപ്പാക്കൂ",
    },
    "ur": {
        "login_code": "آپ کا سائن ان کوڈ",
        "reset_code": "آپ کا پاس ورڈ ری سیٹ کوڈ",
        "password_changed": "آپ کا پاس ورڈ بدل دیا گیا",
        "mfa": "آپ کا سائن ان کوڈ",
        "verify": "اپنی ای میل کی تصدیق کریں",
        "register": "اکاؤنٹ بنانے کے لیے اپنی ای میل کی تصدیق کریں",
    },
}
# The email text of the codes that are not a sign-in / reset (no WhatsApp template needed for these)
EMAIL_TEXTS = {
    "en": "{code} is your code to confirm this email address. It works for 5 minutes. If you did not ask for it, ignore this email.",
    "hi": "{code} इस ईमेल पते को पक्का करने का कोड है। यह 5 मिनट चलेगा। अगर आपने यह नहीं माँगा, तो इस ईमेल को अनदेखा करें।",
    "ar": "{code} هو رمز تأكيد عنوان البريد الإلكتروني هذا. صالح لمدة 5 دقائق. إذا لم تطلبه، تجاهل هذه الرسالة.",
    "mr": ("हा ईमेल पत्ता पडताळण्यासाठी तुमचा कोड {code} आहे. तो 5 मिनिटे चालतो. तुम्ही हा मागितला नसेल तर हा "
           "ईमेल दुर्लक्षित करा."),
    "ta": ("{code} இந்த மின்னஞ்சல் முகவரியை உறுதிசெய்வதற்கான உங்கள் கோடு. இது 5 நிமிடங்கள் வேலை செய்யும். நீங்கள் "
           "கேட்கவில்லை என்றால், இந்த மின்னஞ்சலைப் புறக்கணிக்கவும்."),
    "te": ("ఈ ఈమెయిల్ చిరునామాను నిర్ధారించడానికి మీ కోడ్ {code}. ఇది 5 నిమిషాలు పనిచేస్తుంది. మీరు అడగకపోతే, ఈ "
           "ఈమెయిల్‌ను పట్టించుకోకండి."),
    "kn": ("ಈ ಇಮೇಲ್ ವಿಳಾಸ ದೃಢೀಕರಿಸಲು ನಿಮ್ಮ ಕೋಡ್ {code}. ಇದು 5 ನಿಮಿಷ ಕೆಲಸ ಮಾಡುತ್ತದೆ. ನೀವು ಇದನ್ನು ಕೇಳದಿದ್ದರೆ, ಈ "
           "ಇಮೇಲ್ ಅನ್ನು ನಿರ್ಲಕ್ಷಿಸಿ."),
    "bn": ("এই ইমেল ঠিকানা নিশ্চিত করার জন্য আপনার কোড {code}। এটা 5 মিনিট কাজ করবে। আপনি না চেয়ে থাকলে এই "
           "ইমেলটা উপেক্ষা করুন।"),
    "ml": ("ഈ ഇമെയിൽ വിലാസം ഉറപ്പാക്കാനുള്ള കോഡ് {code} ആണ്. ഇത് 5 മിനിറ്റ് മാത്രം പ്രവർത്തിക്കും. നിങ്ങൾ ഇത് "
           "ചോദിച്ചില്ലെങ്കിൽ ഈ ഇമെയിൽ അവഗണിക്കൂ."),
    "ur": ("اس ای میل کی تصدیق کے لیے آپ کا کوڈ {code} ہے۔ یہ 5 منٹ تک چلتا ہے۔ اگر آپ نے یہ نہیں مانگا تو اس ای "
           "میل کو نظر انداز کریں۔"),
}
CHANGED_TEXTS = {
    "en": "Your password was changed. If this wasn't you, tell HR now.",
    "hi": "आपका पासवर्ड बदल दिया गया है। अगर यह आपने नहीं किया, तो तुरंत HR को बताएँ।",
    "ar": "تم تغيير كلمة المرور الخاصة بك. إذا لم تقم بذلك، أخبر الموارد البشرية فوراً.",
    "mr": "तुमचा पासवर्ड बदलला आहे. हे तुम्ही केले नसेल तर लगेच HR ला कळवा.",
    "ta": "உங்கள் கடவுச்சொல் மாற்றப்பட்டது. இது நீங்கள் இல்லையென்றால், உடனே HR-இடம் சொல்லுங்கள்.",
    "te": "మీ పాస్‌వర్డ్ మార్చబడింది. ఇది మీరు చేయకపోతే, వెంటనే HRకి చెప్పండి.",
    "kn": "ನಿಮ್ಮ ಪಾಸ್‌ವರ್ಡ್ ಬದಲಾಗಿದೆ. ಇದನ್ನು ನೀವು ಮಾಡದಿದ್ದರೆ, ಈಗಲೇ HR ಗೆ ತಿಳಿಸಿ.",
    "bn": "আপনার পাসওয়ার্ড বদলানো হয়েছে। এটা আপনি না করে থাকলে এখনই HR-কে জানান।",
    "ml": "നിങ്ങളുടെ പാസ്‌വേഡ് മാറ്റി. ഇത് നിങ്ങൾ ചെയ്തതല്ലെങ്കിൽ ഉടൻ HR-നെ അറിയിക്കൂ.",
    "ur": "آپ کا پاس ورڈ بدل دیا گیا۔ اگر یہ آپ نے نہیں کیا تو ابھی HR کو بتائیں۔",
}
CHANGED_TEXT = CHANGED_TEXTS["en"]


def mask_email(email: str | None) -> str | None:
    if not email or "@" not in email:
        return None
    local, dom = email.rsplit("@", 1)
    return f"{local[:2]}•••@{dom}"


def mask_phone(phone: str | None) -> str | None:
    return f"•••• {phone[-4:]}" if phone else None


def contacts(db: Session, emp: Employee) -> dict:
    """The person's email (a real one) and phone (E.164), and whether each is verified."""
    email = emp.email.lower() if emp.email and emp.has_email else None
    phone = phone_of(db, emp)
    return {"email": email, "email_verified": bool(email and emp.email_verified_at),
            "phone": phone, "phone_verified": bool(phone and emp.phone_verified_at)}


def contacts_view(db: Session, emp: Employee) -> dict:
    """For the person's own pages: masked addresses and the verified marks."""
    c = contacts(db, emp)
    return {"email": mask_email(c["email"]), "email_verified": c["email_verified"],
            "email_verified_at": emp.email_verified_at.isoformat() if c["email_verified"] else None,
            "phone": mask_phone(c["phone"]), "phone_verified": c["phone_verified"],
            "phone_verified_at": emp.phone_verified_at.isoformat() if c["phone_verified"] else None}


def _phone_chans(chans: list[str], strict: bool = True) -> list[str]:
    """The phone channels of HR's list, in its order. Not strict (2-step, verify): both when HR ticked none."""
    phones = [c for c in chans if c in ("whatsapp", "sms")]
    return phones if (phones or strict) else ["whatsapp", "sms"]


def _destinations(db: Session, emp: Employee, via: str, purpose: str, typed_phone: str | None,
                  chans: list[str], phone_ok: list[str], cfg: dict, shared: bool = False) -> list[tuple[str, str]]:
    """[('phone', +E164), ('email', address)]: where this person's code goes (roadmap 18 B).
    17's order is kept for "first": a password reset goes to a real email first, a sign-in to the
    phone first (and a phone typed gets it first). A shared phone gets it on the phone only."""
    c = contacts(db, emp)
    phone = typed_phone or c["phone"]
    phone_verified = c["phone_verified"] and phone == c["phone"]
    internal = purpose == "mfa"
    can_phone = bool(phone) and any(ch in _phone_chans(chans, strict=not internal) for ch in phone_ok)
    can_email = bool(c["email"]) and ("email" in chans or internal)
    if shared:
        return [("phone", phone)] if can_phone else []
    cands = []
    if can_phone:
        cands.append(("phone", phone, phone_verified))
    if can_email:
        cands.append(("email", c["email"], c["email_verified"]))
    if purpose == "mfa" or any(v for _, _, v in cands):
        cands = [x for x in cands if x[2]]               # only verified addresses once there is one
    order = ("email", "phone") if purpose == "reset" and via != "phone" else ("phone", "email")
    cands.sort(key=lambda x: order.index(x[0]))
    if cfg.get("deliver_to") == "first":
        cands = cands[:1]
    return [(k, to) for k, to, _ in cands]


def mfa_destinations(db: Session, emp: Employee, cfg: dict | None = None) -> list[tuple[str, str]]:
    """Where a 2-step code would go: the verified email and phone (all, or the first, as HR set)."""
    from app.services import messaging
    cfg = cfg or settings_of(db)
    return _destinations(db, emp, "code", "mfa", None, [c for c in (cfg.get("channels") or []) if c in CHANNELS],
                         messaging.phone_channels(db), cfg)


def _limits(db: Session, key: str, purpose: str, ip: str | None) -> None:
    """The 17 limits: 20 an hour per address, 5 an hour per login, 60 s between codes (the code
    already sent still works)."""
    if ip and db.query(LoginCode.id).filter(LoginCode.ip_address == ip, LoginCode.created_at >= _since(3600)).count() \
            >= PER_IP_HOUR:
        raise _too_many("Too many codes asked for from this network. Please try again later.", 900)
    recent = (db.query(LoginCode).filter(LoginCode.login_key == key, LoginCode.created_at >= _since(3600))
              .order_by(LoginCode.id.desc()).all())
    if len(recent) >= PER_LOGIN_HOUR:
        raise _too_many("Too many codes asked for in an hour. Please try again later.", 900)
    last = next((r for r in recent if r.purpose == purpose), None)
    if last is not None and (_now() - last.created_at).total_seconds() < GAP:
        wait = GAP - int((_now() - last.created_at).total_seconds())
        from app.core.errors import AppError                       # the code already sent still works
        raise AppError(429, f"A code was just sent. You can ask for a new one in {wait} seconds.",
                       code="otp_recently_sent", headers={"Retry-After": str(wait)})


def _person_over_limit(db: Session, emp: Employee) -> bool:
    return db.query(LoginCode.id).filter(LoginCode.employee_ids.like(f"%,{emp.id},%"),
                                         LoginCode.created_at >= _since(3600)).count() >= PER_PERSON_HOUR


def _new_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _issue(db: Session, *, purpose: str, key: str, people: list[Employee], dests: list[tuple[str, str]],
           ip: str | None, lang: str | None, chans: list[str], background: bool = True) -> LoginCode:
    """Writes the code row (only the newest code of a login works) and sends: one code to the phone
    and, with all channels at once, another to the email. With all channels at once the phone code
    goes on WhatsApp AND SMS together (roadmap 19; the same code, channel "both"); with "first",
    WhatsApp, then SMS when WhatsApp fails. Nothing is sent when
    `dests` is empty (a login that matched nobody): the row exists all the same."""
    from app.services import messaging
    now = _now()
    for old in db.query(LoginCode).filter(LoginCode.login_key == key, LoginCode.purpose == purpose,
                                          LoginCode.used_at.is_(None)).all():
        old.used_at = now
    phone = next((to for k, to in dests if k == "phone"), None)
    email = next((to for k, to in dests if k == "email"), None)
    first, second = _new_code(), _new_code()
    row = LoginCode(purpose=purpose, login_key=key,
                    employee_ids=f",{','.join(str(p.id) for p in people)}," if people and dests else "",
                    target=phone or email, channel=None, code_hash=_hash(purpose, key, first),
                    email_to=email if phone and email else None,
                    email_hash=_hash(purpose, key, second) if phone and email else None,
                    tries=0, ip_address=ip, created_at=now, expires_at=now + TTL)
    db.add(row)
    db.commit()
    if not dests:
        return row
    lang = lang if lang in messaging.TEXTS else "en"
    event = "reset_code" if purpose == "reset" else "login_code"
    one = people[0] if len(people) == 1 else None
    if phone:
        row_id = row.id

        def after(sess, final_log):
            r = sess.get(LoginCode, row_id)
            if r is not None:
                r.channel = final_log.channel
                sess.commit()
        together = settings_of(db).get("deliver_to", "all") != "first"     # roadmap 19: WhatsApp AND SMS
        log = messaging.send_code(db, phone, event, first, employee_id=one.id if one else None, lang=lang,
                                  channels=_phone_chans(chans, strict=purpose in PURPOSES),
                                  background=background, after=after, together=together)
        row.channel = (getattr(log, "channel_summary", None) or log.channel) if log is not None else None
    if email:
        code = second if phone else first
        if purpose in ("verify", "register"):
            text = EMAIL_TEXTS.get(lang, EMAIL_TEXTS["en"]).replace("{code}", code)
            subject = SUBJECTS.get(lang, SUBJECTS["en"])[purpose]
        else:
            text = messaging.render(event, lang, {"code": code})
            subject = SUBJECTS.get(lang, SUBJECTS["en"])["mfa" if purpose == "mfa" else event]
        _email(email, subject,
               f"<p style='font-size:16px'>{text}</p><p style='font-size:28px;letter-spacing:6px'><b>{code}</b></p>")
        if not phone:
            row.channel = "email"
    db.commit()
    return row


def send(db: Session, login: str, purpose: str, request: Request | None = None, background: bool = True) -> dict:
    """Always {sent, resend_after, expires_in} (or 403 when the feature is off, 429 over a limit)."""
    from app.services import login_security, messaging
    if purpose not in PURPOSES:
        raise _err("purpose", "login or reset")
    cfg = settings_of(db)
    if purpose == "login" and (not cfg["enabled"] or settings.hr_only):
        raise HTTPException(403, "Sign-in with a code is not turned on. Sign in with your password.")
    if purpose == "reset" and not cfg["reset_enabled"]:
        raise HTTPException(403, "Resetting a password by yourself is not turned on. Ask HR to reset it.")
    key, via, people, typed_phone = lookup(db, login)
    if not key:
        raise _err("login", "Enter your mobile number, employee code or email")
    ip = _ip(request)
    _limits(db, key, purpose, ip)

    # Roadmap 18 C: an email typed is only for accounts on the allowed domains (the same answer otherwise)
    if via == "email" and people and not login_security.email_allowed(db, people[0].email):
        people = []
    # Who gets it: silently nobody when the login matched nobody allowed to use codes
    shared = via == "phone" and len(people) > 1
    if shared:
        people = [p for p in people if p.role != "admin"]           # a shared phone never lists HR
    eligible = []
    for p in people:
        if refusal(db, p, purpose, cfg):
            continue
        if _person_over_limit(db, p):
            continue                                                # their own hourly limit (any login typed)
        eligible.append(p)

    chans = [c for c in (cfg.get("channels") or []) if c in CHANNELS]
    phone_ok = messaging.phone_channels(db)
    dests = (_destinations(db, eligible[0], via, purpose, typed_phone, chans, phone_ok, cfg, shared=shared)
             if eligible else [])
    if not dests:
        eligible = []
    _issue(db, purpose=purpose, key=key, people=eligible, dests=dests, ip=ip,
           lang=eligible[0].language if eligible else "en", chans=chans, background=background)
    return {"sent": True, "resend_after": GAP, "expires_in": int(TTL.total_seconds())}


# ─────────────────────────────────────────────────────────────── roadmap 18: 2-step, verify, register

def _match(row: LoginCode, purpose: str, key: str, code: str) -> str | None:
    """'target' / 'email' (which code it was) or None. Both compared, in constant time."""
    h = _hash(purpose, key, code)
    a = hmac.compare_digest(row.code_hash, h)
    b = hmac.compare_digest(row.email_hash or ("0" * 64), h)
    return "target" if a else ("email" if b and row.email_hash else None)


def _mark_verified(db: Session, emp: Employee, row: LoginCode, which: str | None) -> None:
    """The address the right code went to is verified, while it is still the person's. The caller commits."""
    to = row.email_to if which == "email" else row.target
    if not to:
        return
    if "@" in to:
        if emp.email and emp.email.lower() == to.lower():
            emp.email_verified_at = _now()
    elif phone_of(db, emp) == to:
        emp.phone_verified_at = _now()


def _wrong(row: LoginCode) -> HTTPException:
    left = MAX_TRIES - (row.tries or 0)
    if left <= 0:
        return _err("code", "Too many wrong tries for this code. Ask for a new one.")
    return _err("code", f"That code is not right. {left} {'try' if left == 1 else 'tries'} left.")


def _digits6(code: str | None) -> str:
    code = "".join(ch for ch in str(code or "") if ch.isdigit())
    if len(code) != 6:
        raise _err("code", "Enter the 6-digit code")
    return code


def _open_row(db: Session, key: str, purpose: str) -> LoginCode:
    row = (db.query(LoginCode).filter(LoginCode.login_key == key, LoginCode.purpose == purpose,
                                      LoginCode.used_at.is_(None))
           .order_by(LoginCode.id.desc()).first())
    if row is None:
        raise _err("code", WRONG)
    if row.expires_at <= _now():
        raise _err("code", "This code has run out. Ask for a new one.")
    if (row.tries or 0) >= MAX_TRIES:
        raise _err("code", "Too many wrong tries for this code. Ask for a new one.")
    return row


def person_key(emp: Employee, purpose: str, kind: str | None = None) -> str:
    return f"emp:{emp.id}" if purpose == "mfa" else f"emp:{emp.id}:{kind}"


def send_person(db: Session, emp: Employee, purpose: str, request: Request | None = None, kind: str | None = None,
                background: bool = True) -> dict:
    """purpose mfa: the 2-step code to the verified email and phone (all, or the first, as HR set);
    purpose verify: a code to the person's email or phone (`kind`), verified or not: the code that
    verifies it. {sent, resend_after, expires_in, to: ['ra•••@dataviv.in', '•••• 0001']}."""
    from app.services import messaging
    cfg = settings_of(db)
    chans = [c for c in (cfg.get("channels") or []) if c in CHANNELS]
    if purpose == "mfa":
        dests = mfa_destinations(db, emp, cfg)
        if not dests:
            raise HTTPException(409, "There is no verified email or phone to send a code to. "
                                     "Use your authenticator app or a recovery code, or ask HR.")
    elif purpose == "verify" and kind in ("email", "phone"):
        c = contacts(db, emp)
        if kind == "email":
            if not c["email"]:
                raise HTTPException(409, "There is no email on your record. Ask HR to add your company email.")
            from app.services.password_links import email_ready
            if not email_ready():
                raise HTTPException(409, "Emails are not set up yet, so no code can be sent. Ask HR.")
            dests = [("email", c["email"])]
        else:
            if not c["phone"]:
                raise HTTPException(409, "There is no mobile number on your record. Ask HR, or My profile → Ask to change.")
            if not messaging.phone_channels(db):
                raise HTTPException(409, "Messages to phones are not set up yet. Ask HR.")
            dests = [("phone", c["phone"])]
    else:
        raise _err("channel", "email or phone")
    key = person_key(emp, purpose, kind)
    ip = _ip(request)
    _limits(db, key, purpose, ip)
    if _person_over_limit(db, emp):
        raise _too_many("Too many codes asked for in an hour. Please try again later.", 900)
    _issue(db, purpose=purpose, key=key, people=[emp], dests=dests, ip=ip, lang=emp.language, chans=chans,
           background=background)
    return {"sent": True, "resend_after": GAP, "expires_in": int(TTL.total_seconds()),
            "to": [mask_email(to) if k == "email" else mask_phone(to) for k, to in dests]}


def check_person(db: Session, emp: Employee, purpose: str, code: str | None, request: Request | None = None,
                 kind: str | None = None, count_failure: bool = False) -> str:
    """The person's own code (mfa / verify). Right: the code is spent, the address it went to is
    verified, and 'email' / 'phone' comes back. Wrong: 422 on "code" (tries left), and with
    `count_failure` (during sign-in) it counts towards the lockout like a wrong password (423)."""
    from app.services import login_security
    from app.services.audit_service import LOGIN_FAILED, log_failure
    code = _digits6(code)
    key = person_key(emp, purpose, kind)
    row = _open_row(db, key, purpose)
    which = _match(row, purpose, key, code)
    if which is None:
        row.tries = (row.tries or 0) + 1
        db.commit()
        if count_failure:
            login_id = emp.email or emp.employee_code
            locked = login_security.record_failure(db, emp, request, login_id, "wrong_code", method="mfa")
            log_failure(db, LOGIN_FAILED, emp.id, request=request, resource_type="session",
                        details={"email": login_id, "reason": "locked_now" if locked else "wrong_code", "method": purpose})
            if locked:
                raise HTTPException(423, login_security.locked_text(locked))
        raise _wrong(row)
    now = _now()
    row.used_at, row.finished_at, row.employee_id = now, now, emp.id
    _mark_verified(db, emp, row, which)
    db.commit()
    to = row.email_to if which == "email" else row.target
    return "email" if to and "@" in to else "phone"


def send_register(db: Session, email: str, request: Request | None = None, lang: str | None = None,
                  background: bool = True) -> dict:
    """Registration, step 1: a code to the email typed. The same answer whether or not an account has
    it (the right code then says so, to the owner of the mailbox only)."""
    key = (email or "").strip().lower()[:120]
    ip = _ip(request)
    _limits(db, key, "register", ip)
    _issue(db, purpose="register", key=key, people=[], dests=[("email", key)], ip=ip, lang=lang, chans=["email"],
           background=background)
    return {"sent": True, "resend_after": GAP, "expires_in": int(TTL.total_seconds())}


def check_register(db: Session, email: str, code: str | None) -> LoginCode:
    """Registration, step 2: the code from the email. Wrong: 422 on "code" (5 tries). The caller spends
    the row (register_done) once the account / request is made, or the email is found taken."""
    code = _digits6(code)
    key = (email or "").strip().lower()[:120]
    row = _open_row(db, key, "register")
    if _match(row, "register", key, code) is None:
        row.tries = (row.tries or 0) + 1
        db.commit()
        raise _wrong(row)
    return row


def register_done(db: Session, row: LoginCode, emp: Employee | None) -> None:
    now = _now()
    row.used_at, row.finished_at = now, now
    row.employee_id = emp.id if emp is not None else None
    db.commit()


def unverified(db: Session) -> dict:
    """HR's list: active people whose email / phone is not verified yet (HR scope applies)."""
    people = db.query(Employee).filter(Employee.is_active == True).order_by(Employee.name).all()  # noqa: E712
    email = [p for p in people if p.email and p.has_email and not p.email_verified_at]
    phone = [p for p in people if (p.phone or "").strip() and not p.phone_verified_at]
    item = lambda p: {"id": p.id, "name": p.name, "employee_code": p.employee_code, "role": p.role}  # noqa: E731
    return {"email_total": len(email), "email": [{**item(p), "email": p.email} for p in email[:LIST_MAX]],
            "phone_total": len(phone), "phone": [{**item(p), "phone": p.phone} for p in phone[:LIST_MAX]]}


# ─────────────────────────────────────────────────────────────── tokens

def _key(purpose: str) -> str:
    return hashlib.sha256(f"hrms-otp-{purpose}:{settings.SECRET_KEY}".encode()).hexdigest()


def _token(typ: str, row: LoginCode, extra: dict) -> str:
    claims = {"typ": typ, "cid": row.id, "exp": _now() + timedelta(minutes=TOKEN_MINUTES), **extra}
    return jwt.encode(claims, _key(typ), algorithm="HS256")


def _read(typ: str, token: str, expired_text: str) -> dict:
    try:
        claims = jwt.decode(token or "", _key(typ), algorithms=["HS256"])
    except JWTError:
        claims = {}
    if claims.get("typ") != typ or not claims.get("cid"):
        raise HTTPException(401, expired_text)
    return claims


def reset_token(row: LoginCode, emp: Employee) -> str:
    return _token("pw_reset", row, {"emp": emp.id})


def _choices(people: list[Employee]) -> list[dict]:
    return [{"id": p.id, "first_name": (p.name or "").split(" ")[0], "employee_code": p.employee_code}
            for p in people]


# ─────────────────────────────────────────────────────────────── verify / choose

def _gate(db: Session, emp: Employee, purpose: str, request: Request | None, login_id: str) -> None:
    """After a right code: a person who may not use it is told why (they proved the phone)."""
    from app.services import login_security
    from app.services.audit_service import LOGIN_FAILED, log_failure
    r = refusal(db, emp, purpose)
    if r is None:
        return
    reason, code, text = r
    log_failure(db, LOGIN_FAILED, emp.id, request=request, resource_type="session",
                details={"email": login_id, "reason": reason, "method": "code"})
    login_security.log_event(db, emp, login_id, False, reason=reason, method="code", request=request)
    raise HTTPException(code, text)


def _locked(db: Session, emp: Employee, request: Request | None, login_id: str) -> None:
    from app.services import login_security
    minutes = login_security.locked_minutes(db, emp, request, login_id)
    if minutes:
        login_security.log_event(db, emp, login_id, False, reason="locked", method="code", request=request)
        raise HTTPException(423, login_security.locked_text(minutes))


def verify(db: Session, login: str, code: str, purpose: str, request: Request | None = None,
           mfa_code: str | None = None, recovery_code: str | None = None) -> dict:
    """{'employee': Employee} (sign in / reset this person), {'choose': [...], 'choice_token'},
    {'reset_token'} or {'mfa_required': True} (HR resetting: the authenticator code next)."""
    from app.services import login_security, mfa
    from app.services.audit_service import LOGIN_FAILED, log_failure
    if purpose not in PURPOSES:
        raise _err("purpose", "login or reset")
    code = "".join(ch for ch in str(code or "") if ch.isdigit())
    if len(code) != 6:
        raise _err("code", "Enter the 6-digit code")
    key = normalise(login)[1]
    now = _now()
    row = (db.query(LoginCode).filter(LoginCode.login_key == key, LoginCode.purpose == purpose,
                                      LoginCode.used_at.is_(None))
           .order_by(LoginCode.id.desc()).first())
    if row is None:
        raise _err("code", WRONG)
    if row.expires_at <= now:
        raise _err("code", "This code has run out. Ask for a new one.")
    if (row.tries or 0) >= MAX_TRIES:
        raise _err("code", "Too many wrong tries for this code. Ask for a new one.")
    people = [p for p in (db.get(Employee, i) for i in row.people()) if p is not None]
    if len(people) == 1 and purpose == "login":      # a locked account may still reset (that clears the lock)
        _locked(db, people[0], request, login)

    which = _match(row, purpose, key, code)
    if which is None:
        row.tries = (row.tries or 0) + 1
        db.commit()
        locked = None
        for p in people:                                             # wrong codes count towards the lock
            m = login_security.record_failure(db, p, request, login, "wrong_code", method="code")
            log_failure(db, LOGIN_FAILED, p.id, request=request, resource_type="session",
                        details={"email": login, "reason": "locked_now" if m else "wrong_code", "method": "code"})
            locked = locked or m
        if locked and len(people) == 1 and purpose == "login":
            raise HTTPException(423, login_security.locked_text(locked))
        left = MAX_TRIES - row.tries
        if left <= 0:
            raise _err("code", "Too many wrong tries for this code. Ask for a new one.")
        raise _err("code", f"That code is not right. {left} {'try' if left == 1 else 'tries'} left.")

    # The code is right
    if len(people) > 1:
        ok = [p for p in people if refusal(db, p, purpose) is None and p.role != "admin"
              and not (purpose == "login" and login_security.locked_minutes(db, p, request))]
        row.used_at = now
        db.commit()
        if not ok:
            raise HTTPException(403, "Nobody on this phone can use a code now. Sign in with your password, or ask HR.")
        if len(ok) > 1:
            return {"choose": _choices(ok),
                    "choice_token": _token("otp_choice", row, {"ids": [p.id for p in ok], "purpose": purpose})}
        people = ok
    if not people:                                    # matched nobody: no code was ever sent, it can't be right
        raise _err("code", WRONG)
    emp = people[0]
    _gate(db, emp, purpose, request, login)

    if purpose == "reset" and emp.role == "admin":
        # roadmap 18: the authenticator, or a recovery code (they come with either 2-step method)
        if not (mfa.has_app(db, emp) or mfa.codes_left(db, emp)):
            row.used_at = now
            db.commit()
            raise HTTPException(403, HR_ASK_OTHER)
        if not (mfa_code or "").strip() and not (recovery_code or "").strip():
            return {"mfa_required": True}                # the code stays valid for the next call
        _locked(db, emp, request, login)                 # the authenticator is guarded by the lock, as at sign-in
        field = "recovery_code" if (recovery_code or "").strip() and not (mfa_code or "").strip() else "mfa_code"
        if mfa.check_any(db, emp, code=(mfa_code or "").strip() or None,
                         recovery_code=(recovery_code or "").strip() or None) is None:
            row.tries = (row.tries or 0) + 1             # and each wrong one uses up one of the code's 5 tries
            db.commit()
            locked = login_security.record_failure(db, emp, request, login, "wrong_code", method="mfa")
            if locked:
                raise HTTPException(423, login_security.locked_text(locked))
            raise _err(field, "That code is not right. Try the newest code from the app."
                       if field == "mfa_code" else "That recovery code is not right, or was used already.")

    row.used_at, row.employee_id = now, emp.id
    if purpose == "login":
        row.finished_at = now
    _mark_verified(db, emp, row, which)                # roadmap 18 D: the address it went to is proven
    db.commit()
    if purpose == "reset":
        return {"reset_token": reset_token(row, emp)}
    return {"employee": emp}


def choose(db: Session, choice_token: str, employee_id: int, request: Request | None = None) -> dict:
    """A shared phone: the person picked. {'employee'} (sign in) or {'reset_token'}. Once only."""
    claims = _read("otp_choice", choice_token, "This step ran out. Ask for a new code.")
    row = db.get(LoginCode, int(claims["cid"]))
    if row is None or row.used_at is None or row.employee_id is not None or row.finished_at is not None:
        raise HTTPException(401, "This step ran out. Ask for a new code.")
    if int(employee_id) not in [int(i) for i in claims.get("ids") or []]:
        raise _err("employee_id", "Choose one of the names shown")
    emp = db.get(Employee, int(employee_id))
    if emp is None:
        raise _err("employee_id", "Choose one of the names shown")
    purpose = claims.get("purpose") or row.purpose
    login_id = emp.email or emp.employee_code or ""
    if purpose == "login":
        _locked(db, emp, request, login_id)
    _gate(db, emp, purpose, request, login_id)
    if emp.role == "admin":
        raise HTTPException(403, "HR accounts sign in with their password and two-step sign-in.")
    row.employee_id = emp.id
    if purpose == "login":
        row.finished_at = _now()
    _mark_verified(db, emp, row, "target")             # a shared phone: the code went to the phone only
    db.commit()
    if purpose == "reset":
        return {"reset_token": reset_token(row, emp)}
    return {"employee": emp}


def before_code_sign_in(db: Session, emp: Employee) -> None:
    """A temporary password (bulk import) is never needed by someone who signs in with codes, and the
    forced "change your password" screen asks for it: it is retired (made unusable) instead. They can
    set their own with Forgot password, or HR gives a new one."""
    if emp.must_change_password:
        from app.core.security import hash_password
        emp.hashed_password = hash_password(secrets.token_urlsafe(32))
        emp.must_change_password = False
        db.commit()


# ─────────────────────────────────────────────────────────────── the new password

def reset_password(db: Session, token: str, new_password: str, request: Request | None = None) -> Employee:
    from app.core.security import hash_password
    from app.routers.auth import revoke_all_sessions
    from app.services import login_security, mfa
    from app.services.audit_service import log_action
    claims = _read("pw_reset", token, "This step ran out. Start again and ask for a new code.")
    row = db.get(LoginCode, int(claims["cid"]))
    emp = db.get(Employee, int(claims.get("emp") or 0))
    if row is None or emp is None or row.purpose != "reset" or row.employee_id != emp.id or row.finished_at is not None:
        raise HTTPException(401, "This step ran out. Start again and ask for a new code.")
    _gate(db, emp, "reset", request, emp.email or emp.employee_code or "")
    problem = login_security.password_problem(new_password)
    if problem:
        raise _err("new_password", problem)
    emp.hashed_password = hash_password(new_password)
    emp.must_change_password = False
    emp.password_pending_at = None                     # roadmap 20: an invited person used Forgot password
    login_security.password_changed(db, emp)
    revoked = revoke_all_sessions(db, emp.id)
    devices = mfa.forget_devices(db, emp.id)          # "remembered devices" skip the authenticator: start over
    login_security.unlock(db, emp)
    row.finished_at = _now()
    db.commit()
    log_action(db, "password_reset_by_code", emp.id,
               {"channel": row.channel, "sessions_revoked": revoked, "devices_forgotten": devices},
               request=request, resource_type="employee", resource_id=emp.id)
    tell_password_changed(db, emp)
    return emp


def tell_password_changed(db: Session, emp: Employee) -> None:
    """In the app, on WhatsApp / SMS (when they said yes to messages) and by email. Never raises."""
    from app.services import messaging, notification_service
    try:
        notification_service.notify(db, emp.id, "Your password was changed", CHANGED_TEXT,
                                    category="security", link="/security", commit=True)
        lang = emp.language if emp.language in SUBJECTS else "en"
        messaging.notify_employee(db, emp, "hr_message", message=CHANGED_TEXTS[lang])
        if emp.email and emp.has_email:
            _email(emp.email, SUBJECTS[lang]["password_changed"], f"<p>{CHANGED_TEXTS[lang]}</p>")
    except Exception:          # noqa: BLE001
        db.rollback()


# ─────────────────────────────────────────────────────────────── HR's screen

def today(db: Session) -> dict:
    """Codes sent today, by channel (a code to the phone and the email at once counts on both, and a
    code on WhatsApp AND SMS counts on each)."""
    start = _now().replace(hour=0, minute=0, second=0, microsecond=0)
    rows = (db.query(LoginCode.channel, LoginCode.purpose, LoginCode.email_to)
            .filter(LoginCode.created_at >= start, LoginCode.channel.isnot(None)).all())
    by_channel: dict[str, int] = {}
    by_purpose: dict[str, int] = {}
    for channel, purpose, email_to in rows:
        for ch in (("whatsapp", "sms") if channel == "both" else (channel,)):
            by_channel[ch] = by_channel.get(ch, 0) + 1
        if email_to:
            by_channel["email"] = by_channel.get("email", 0) + 1
        by_purpose[purpose] = by_purpose.get(purpose, 0) + 1
    signed_in = db.query(LoginCode.id).filter(LoginCode.created_at >= start, LoginCode.purpose == "login",
                                              LoginCode.finished_at.isnot(None)).count()
    resets = db.query(LoginCode.id).filter(LoginCode.created_at >= start, LoginCode.purpose == "reset",
                                           LoginCode.finished_at.isnot(None)).count()
    return {"sent": len(rows), "by_channel": by_channel, "by_purpose": by_purpose,
            "signed_in": signed_in, "passwords_reset": resets}


def data_check(db: Session) -> dict:
    """Active non-HR people who can't get a code on a phone (none / invalid), and shared phones.
    The caller's HR scope applies (an entity HR sees their people)."""
    from app.models.location import Location
    from app.services import location_service, messaging, org_scope
    countries: dict[int, str | None] = {}
    for loc in db.query(Location).execution_options(skip_scope=True).all():
        ent = org_scope.entity_of_location(db, loc)
        countries[loc.id] = ent.country if ent else None
    default = location_service.default_location(db)
    default_country = countries.get(default.id) if default is not None else None
    people = (db.query(Employee).filter(Employee.is_active == True, Employee.role != "admin")  # noqa: E712
              .order_by(Employee.name).all())
    no_phone, invalid, phones = [], [], {}
    for e in people:
        item = {"id": e.id, "name": e.name, "employee_code": e.employee_code}
        if not (e.phone or "").strip():
            no_phone.append({**item, "has_email": bool(e.email) and e.has_email})
            continue
        n = messaging.e164(e.phone, countries.get(e.location_id, default_country) if e.location_id else default_country)
        if not n:
            invalid.append({**item, "phone": e.phone})
            continue
        phones.setdefault(n, []).append(item)
    shared = sorted(([{"phone": p, "people": len(v), "names": [x["name"] for x in v][:6]}
                      for p, v in phones.items() if len(v) > 1]), key=lambda x: -x["people"])
    return {"no_phone": no_phone[:LIST_MAX], "no_phone_total": len(no_phone),
            "invalid_phone": invalid[:LIST_MAX], "invalid_phone_total": len(invalid),
            "shared_phones": shared[:LIST_MAX], "shared_phones_total": len(shared),
            "people_on_shared_phones": sum(x["people"] for x in shared)}
