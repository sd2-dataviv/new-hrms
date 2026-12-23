"""Roadmap 20: "set your password" links, for the Admins a system root creates, new system roots,
and the people HR adds with "Email a link to set the password".

  issue(db, who, purpose, ...)   a new link (ends the person's older ones) and the email
  view(db, token)                what the /set-password page shows: ok / expired / used / invalid
  set_password(db, token, pw)    the password chosen; the link is used up; the email is verified
  request_new(db, token, req)    "Send me a new link" from an expired link: always the same answer

The token is 32 random bytes; only its SHA-256 is stored. Valid 2 days, works once. Until the
password is set the account can't sign in (`password_pending_at`).

The link's address: PUBLIC_APP_URL; without it, the address of the browser of the root / HR who
made it (an authenticated request), kept on the link so a new link asked for later goes to the
same app. A public request ("Send me a new link") never chooses the address: a caller could
otherwise get a real person's token mailed inside a link to their own site.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import threading
from datetime import datetime, timedelta
from html import escape

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.langs import RTL
from app.core.security import hash_password
from app.models.employee import Employee
from app.models.system_user import PasswordLink, SystemUser

TTL = timedelta(days=2)
GAP = 60                        # seconds between new links for one person
PER_SUBJECT_HOUR = 5
PER_IP_HOUR = 20
ORIGIN_RE = re.compile(r"^https?://[A-Za-z0-9.\-]+(:\d{1,5})?$")


def _now() -> datetime:
    return datetime.utcnow()


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _ip(request: Request | None) -> str | None:
    from app.services.login_security import client_ip
    return client_ip(request)


def email_ready() -> bool:
    from app.services import central_settings
    return central_settings.email_ready()


def trusted_base(request: Request | None) -> str | None:
    """The app address for a link made by a signed-in root / HR: PUBLIC_APP_URL, else their browser's."""
    public = (settings.PUBLIC_APP_URL or "").strip().rstrip("/")
    if public:
        return public
    if request is None:
        return None
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if not origin:
        ref = request.headers.get("referer") or ""
        m = re.match(r"^(https?://[^/]+)", ref)
        origin = m.group(1) if m else ""
    return origin if ORIGIN_RE.match(origin) else None


def kind_of(who) -> str:
    return "system" if isinstance(who, SystemUser) else "employee"


def _subject(db: Session, link: PasswordLink):
    model = SystemUser if link.subject == "system" else Employee
    q = db.query(model)
    if model is Employee:
        q = q.execution_options(skip_scope=True)
    return q.filter(model.id == link.subject_id).first()


# ─────────────────────────────────────────────────────────────── the email

SUBJECTS = {"en": "Set your password", "hi": "अपना पासवर्ड सेट करें", "ar": "عيّن كلمة المرور",
            "mr": "तुमचा पासवर्ड सेट करा",
            "ta": "உங்கள் கடவுச்சொல்லை அமைக்கவும்",
            "te": "మీ పాస్‌వర్డ్ సెట్ చేయండి",
            "kn": "ನಿಮ್ಮ ಪಾಸ್‌ವರ್ಡ್ ಸೆಟ್ ಮಾಡಿ",
            "bn": "আপনার পাসওয়ার্ড সেট করুন",
            "ml": "നിങ്ങളുടെ പാസ്‌വേഡ് സെറ്റ് ചെയ്യൂ",
            "ur": "اپنا پاس ورڈ بنائیں"}
TEXTS = {
    "en": {"hi": "Hi {name}!", "invite": "The Administrator created an account for you.",
           "new_link": "Here is a new link to set your password.", "login": "Login",
           "button": "Click here to set your password",
           "valid": "This link is valid for 2 days. After it expires, you can request a new one."},
    "hi": {"hi": "नमस्ते {name}!", "invite": "एडमिनिस्ट्रेटर ने आपके लिए एक खाता बनाया है।",
           "new_link": "पासवर्ड सेट करने का नया लिंक यह रहा।", "login": "लॉगिन",
           "button": "अपना पासवर्ड सेट करने के लिए यहाँ क्लिक करें",
           "valid": "यह लिंक 2 दिन चलेगा। इसके बाद आप नया लिंक माँग सकते हैं।"},
    "ar": {"hi": "مرحباً {name}!", "invite": "أنشأ المسؤول حساباً لك.",
           "new_link": "إليك رابطاً جديداً لتعيين كلمة المرور.", "login": "اسم الدخول",
           "button": "انقر هنا لتعيين كلمة المرور",
           "valid": "هذا الرابط صالح لمدة يومين. بعد انتهاء صلاحيته يمكنك طلب رابط جديد."},
    "mr": {
        "hi": "नमस्कार {name}!",
        "invite": "ॲडमिनिस्ट्रेटरने तुमच्यासाठी खाते तयार केले आहे.",
        "new_link": "पासवर्ड सेट करण्यासाठी ही नवीन लिंक आहे.",
        "login": "लॉगिन",
        "button": "तुमचा पासवर्ड सेट करण्यासाठी इथे क्लिक करा",
        "valid": "ही लिंक 2 दिवस वैध आहे. मुदत संपल्यानंतर तुम्ही नवीन लिंक मागू शकता.",
    },
    "ta": {
        "hi": "வணக்கம் {name}!",
        "invite": "நிர்வாகி உங்களுக்காக ஒரு கணக்கை உருவாக்கியுள்ளார்.",
        "new_link": "உங்கள் கடவுச்சொல்லை அமைக்க புதிய லிங்க் இதோ.",
        "login": "உள்நுழைவு",
        "button": "கடவுச்சொல்லை அமைக்க இங்கே கிளிக் செய்யவும்",
        "valid": "இந்த லிங்க் 2 நாட்கள் செல்லும். காலாவதியான பின், புதியதைக் கேட்கலாம்.",
    },
    "te": {
        "hi": "నమస్కారం {name}!",
        "invite": "అడ్మినిస్ట్రేటర్ మీ కోసం ఒక ఖాతా తెరిచారు.",
        "new_link": "మీ పాస్‌వర్డ్ సెట్ చేయడానికి కొత్త లింక్ ఇదిగో.",
        "login": "లాగిన్",
        "button": "మీ పాస్‌వర్డ్ సెట్ చేయడానికి ఇక్కడ క్లిక్ చేయండి",
        "valid": "ఈ లింక్ 2 రోజులు పనిచేస్తుంది. గడువు ముగిసిన తర్వాత, కొత్తది అడగవచ్చు.",
    },
    "kn": {
        "hi": "ನಮಸ್ಕಾರ {name}!",
        "invite": "ಆಡ್ಮಿನಿಸ್ಟ್ರೇಟರ್ ನಿಮಗಾಗಿ ಖಾತೆ ರಚಿಸಿದ್ದಾರೆ.",
        "new_link": "ನಿಮ್ಮ ಪಾಸ್‌ವರ್ಡ್ ಸೆಟ್ ಮಾಡಲು ಹೊಸ ಲಿಂಕ್ ಇಲ್ಲಿದೆ.",
        "login": "ಲಾಗಿನ್",
        "button": "ನಿಮ್ಮ ಪಾಸ್‌ವರ್ಡ್ ಸೆಟ್ ಮಾಡಲು ಇಲ್ಲಿ ಕ್ಲಿಕ್ ಮಾಡಿ",
        "valid": "ಈ ಲಿಂಕ್ 2 ದಿನ ಮಾನ್ಯ. ಅವಧಿ ಮುಗಿದ ನಂತರ, ಹೊಸದನ್ನು ಕೇಳಬಹುದು.",
    },
    "bn": {
        "hi": "হ্যালো {name}!",
        "invite": "অ্যাডমিনিস্ট্রেটর আপনার জন্য একটা অ্যাকাউন্ট তৈরি করেছেন।",
        "new_link": "পাসওয়ার্ড সেট করার জন্য এই নতুন লিংক।",
        "login": "লগইন",
        "button": "পাসওয়ার্ড সেট করতে এখানে ক্লিক করুন",
        "valid": "এই লিংক 2 দিন বৈধ থাকবে। মেয়াদ শেষ হলে নতুন লিংক চাইতে পারেন।",
    },
    "ml": {
        "hi": "നമസ്കാരം {name}!",
        "invite": "അഡ്മിനിസ്ട്രേറ്റർ നിങ്ങൾക്കായി ഒരു അക്കൗണ്ട് തുടങ്ങിയിട്ടുണ്ട്.",
        "new_link": "പാസ്‌വേഡ് സെറ്റ് ചെയ്യാനുള്ള പുതിയ ലിങ്ക് ഇതാ.",
        "login": "ലോഗിൻ",
        "button": "പാസ്‌വേഡ് സെറ്റ് ചെയ്യാൻ ഇവിടെ ക്ലിക്ക് ചെയ്യൂ",
        "valid": "ഈ ലിങ്കിന് 2 ദിവസം സാധുതയുണ്ട്. അതിനുശേഷം നിങ്ങൾക്ക് പുതിയ ലിങ്ക് ചോദിക്കാം.",
    },
    "ur": {
        "hi": "السلام علیکم {name}!",
        "invite": "ایڈمنسٹریٹر نے آپ کے لیے اکاؤنٹ بنایا ہے۔",
        "new_link": "اپنا پاس ورڈ بنانے کے لیے یہ نیا لنک ہے۔",
        "login": "لاگ ان",
        "button": "پاس ورڈ بنانے کے لیے یہاں کلک کریں",
        "valid": "یہ لنک 2 دن تک درست ہے۔ مدت ختم ہونے کے بعد آپ نیا لنک مانگ سکتے ہیں۔",
    },
}


def email_html(name: str, login: str, url: str, purpose: str, lang: str = "en") -> str:
    t = TEXTS.get(lang, TEXTS["en"])
    rtl = ' dir="rtl"' if lang in RTL else ""
    return (f"<div{rtl} style='font-family:Arial,sans-serif;font-size:15px;line-height:1.6'>"
            f"<p>{escape(t['hi'].format(name=name))}</p>"
            f"<p>{escape(t['invite'] if purpose == 'invite' else t['new_link'])}<br>"
            f"{escape(t['login'])}: <b>{escape(login)}</b></p>"
            f"<p><a href='{escape(url, quote=True)}' style='display:inline-block;padding:10px 18px;background:#4f46e5;"
            f"color:#fff;border-radius:6px;text-decoration:none'>{escape(t['button'])}</a></p>"
            f"<p style='color:#555'>{escape(t['valid'])}</p></div>")


def _send(to: str, subject: str, html: str) -> None:
    def work():
        try:
            from app.services.alert_service import _send_email
            _send_email(to, subject, html)
        except Exception as err:          # noqa: BLE001
            print(f"[LINKS] email not sent: {err}")
    threading.Thread(target=work, daemon=True, name="password-link-email").start()


# ─────────────────────────────────────────────────────────────── issue / read / use

def issue(db: Session, who, purpose: str = "invite", *, base: str | None = None, request: Request | None = None,
          by_system: int | None = None, by_employee: int | None = None, ip: str | None = None) -> dict:
    """A new link for an employee or a system user (their older unused links end) and the email to
    their own address. {url, emailed, expires_at}. Commits. `url` is None when no app address is
    known (PUBLIC_APP_URL not set and no browser to take it from)."""
    if not who.email:
        raise HTTPException(409, "This account has no email, so no link can be sent. Give a temporary password instead.")
    now = _now()
    kind = kind_of(who)
    for old in db.query(PasswordLink).filter(PasswordLink.subject == kind, PasswordLink.subject_id == who.id,
                                             PasswordLink.used_at.is_(None)).all():
        old.used_at = now
    token = secrets.token_urlsafe(32)
    base = base or trusted_base(request)
    url = f"{base}/set-password?token={token}" if base else None
    ready = email_ready() and url is not None
    link = PasswordLink(subject=kind, subject_id=who.id, token_hash=_hash(token), purpose=purpose,
                        sent_to=who.email, emailed=ready, ip_address=ip or _ip(request), base_url=base,
                        expires_at=now + TTL, created_by_system=by_system, created_by_employee=by_employee,
                        created_at=now)
    db.add(link)
    db.commit()
    if ready:
        lang = getattr(who, "language", None) or "en"
        _send(who.email, SUBJECTS.get(lang, SUBJECTS["en"]),
              email_html(who.name, who.email, url, purpose, lang))
    return {"url": url, "emailed": ready, "expires_at": link.expires_at.isoformat() + "Z"}


def _find(db: Session, token: str | None) -> PasswordLink | None:
    if not token or len(token) > 200:
        return None
    return db.query(PasswordLink).filter(PasswordLink.token_hash == _hash(token)).first()


def _state(link: PasswordLink | None, who) -> str:
    if link is None or who is None:
        return "invalid"
    if not who.is_active:
        return "invalid"
    if link.used_at is not None:
        return "used"
    if link.expires_at <= _now():
        return "expired"
    return "ok"


def view(db: Session, token: str | None) -> dict:
    link = _find(db, token)
    who = _subject(db, link) if link else None
    st = _state(link, who)
    if st == "invalid":
        return {"state": "invalid"}
    return {"state": st, "name": who.name, "login": who.email, "kind": link.subject,
            "expires_at": link.expires_at.isoformat() + "Z"}


def set_password(db: Session, token: str | None, password: str, request: Request | None = None) -> dict:
    from app.services import login_security
    from app.services.audit_service import log_action
    link = _find(db, token)
    who = _subject(db, link) if link else None
    st = _state(link, who)
    if st != "ok":
        raise HTTPException(410 if st in ("expired", "used") else 404,
                            {"expired": "This link has expired. Ask for a new one.",
                             "used": "This link was already used. Sign in, or use Forgot password."}
                            .get(st, "This link is not valid."))
    problem = login_security.password_problem(password)
    if problem:
        raise login_security._err("password", problem)
    now = _now()
    who.hashed_password = hash_password(password)
    who.password_pending_at = None
    link.used_at = now
    if isinstance(who, Employee):
        who.must_change_password = False
        if who.email and link.sent_to and who.email.lower() == link.sent_to.lower():
            who.email_verified_at = now                    # the link reached this inbox
        login_security.password_changed(db, who)
        login_security.unlock(db, who)
    else:
        who.failed_count, who.locked_until = 0, None
    db.commit()
    log_action(db, "password_set_by_link", who.id if isinstance(who, Employee) else None,
               {"kind": link.subject, "purpose": link.purpose}, request=request,
               resource_type="system_user" if link.subject == "system" else "employee", resource_id=who.id,
               system_user_id=who.id if link.subject == "system" else None)
    return {"kind": link.subject, "login": who.email}


def _too_many(text: str, retry_after: int) -> HTTPException:
    return HTTPException(429, text, headers={"Retry-After": str(retry_after)})


def request_new(db: Session, token: str | None, request: Request | None = None) -> dict:
    """"Send me a new link" (from an expired or unused link). The same answer whatever the link is;
    the new link goes only to the account's own email, at the address the old one was made for."""
    answer = {"sent": True}
    ip = _ip(request)
    since = _now() - timedelta(hours=1)
    if ip and db.query(PasswordLink.id).filter(PasswordLink.ip_address == ip, PasswordLink.purpose == "new_link",
                                               PasswordLink.created_at >= since).count() >= PER_IP_HOUR:
        raise _too_many("Too many links asked for from this network. Please try again later.", 900)
    link = _find(db, token)
    who = _subject(db, link) if link else None
    st = _state(link, who)
    if st not in ("expired", "ok") or not who.email:
        return answer
    # the gap and the hourly limit count only links asked for this way, not the invitation itself
    # (someone opening the email right after the root / HR sent it must not be refused silently)
    recent = (db.query(PasswordLink).filter(PasswordLink.subject == link.subject,
                                            PasswordLink.subject_id == link.subject_id,
                                            PasswordLink.purpose == "new_link",
                                            PasswordLink.created_at >= since)
              .order_by(PasswordLink.id.desc()).all())
    if len(recent) >= PER_SUBJECT_HOUR or (recent and (_now() - recent[0].created_at).total_seconds() < GAP):
        return answer
    base = (settings.PUBLIC_APP_URL or "").strip().rstrip("/") or link.base_url
    out = issue(db, who, "new_link", base=base, ip=ip)
    if not out["emailed"] and out["url"] and not settings.is_production:      # a test stack without email
        print(f"[LINKS] email is not set up: the new link for {who.email} is {out['url']}")
    return answer


def status_of(db: Session, who) -> dict:
    """For the root's / HR's lists: invited (waiting), link expired, or active."""
    if who.password_pending_at is None:
        return {"status": "active" if who.is_active else "inactive"}
    last = (db.query(PasswordLink).filter(PasswordLink.subject == kind_of(who), PasswordLink.subject_id == who.id)
            .order_by(PasswordLink.id.desc()).first())
    expired = last is None or last.used_at is not None or last.expires_at <= _now()
    return {"status": "link_expired" if expired else "invited",
            "link_expires_at": (last.expires_at.isoformat() + "Z") if last else None,
            "emailed": bool(last and last.emailed)}
