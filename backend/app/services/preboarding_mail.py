"""
§80 D6: the join link by e-mail too, with the joining date and the documents to send, in the joiner's language.

  send(db, c, url)   e-mails the joiner when they have an address (and the "Pre-boarding link" message is on);
                     logged in the messaging log like the WhatsApp / SMS sends; returns the log's status or None
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.candidate import Candidate
from app.services import recruit_texts
from app.services.recruit_texts import t

EVENT = "preboarding_link"

recruit_texts.add({
    "en": {"pbw_subject": "Welcome to {company}: before you join", "pbw_joining": "Your joining date: {date}",
           "pbw_documents": "Documents to send on the link:", "pbw_by": "by {date}", "pbw_optional": "optional",
           "pbw_expiry": "The link works until {date}. Please do not share it."},
    "hi": {"pbw_subject": "{company} में आपका स्वागत है: जॉइन करने से पहले", "pbw_joining": "आपकी जॉइनिंग की तारीख़: {date}",
           "pbw_documents": "लिंक पर भेजने वाले दस्तावेज़:", "pbw_by": "{date} तक", "pbw_optional": "वैकल्पिक",
           "pbw_expiry": "यह लिंक {date} तक काम करेगा। कृपया इसे किसी से साझा न करें।"},
    "ar": {"pbw_subject": "مرحباً بك في {company}: قبل انضمامك", "pbw_joining": "تاريخ انضمامك: {date}",
           "pbw_documents": "المستندات المطلوب إرسالها عبر الرابط:", "pbw_by": "بحلول {date}", "pbw_optional": "اختياري",
           "pbw_expiry": "يعمل الرابط حتى {date}. يرجى عدم مشاركته."},
    "mr": {"pbw_subject": "{company} मध्ये तुमचे स्वागत आहे: जॉइन होण्याआधी", "pbw_joining": "तुमची जॉइनिंगची तारीख: {date}",
           "pbw_documents": "लिंकवर पाठवायची कागदपत्रे:", "pbw_by": "{date} पर्यंत", "pbw_optional": "ऐच्छिक",
           "pbw_expiry": "ही लिंक {date} पर्यंत चालेल. कृपया ती कोणाशीही शेअर करू नका."},
    "ta": {"pbw_subject": "{company}-க்கு வரவேற்கிறோம்: நீங்கள் சேர்வதற்கு முன்", "pbw_joining": "நீங்கள் சேரும் தேதி: {date}",
           "pbw_documents": "இணைப்பில் அனுப்ப வேண்டிய ஆவணங்கள்:", "pbw_by": "{date}க்குள்", "pbw_optional": "விருப்பத்தேர்வு",
           "pbw_expiry": "இந்த இணைப்பு {date} வரை செயல்படும். தயவுசெய்து இதைப் பகிர வேண்டாம்."},
    "te": {"pbw_subject": "{company}కు స్వాగతం: మీరు చేరే ముందు", "pbw_joining": "మీరు చేరే తేదీ: {date}",
           "pbw_documents": "లింక్‌లో పంపాల్సిన పత్రాలు:", "pbw_by": "{date} లోపు", "pbw_optional": "ఐచ్ఛికం",
           "pbw_expiry": "ఈ లింక్ {date} వరకు పనిచేస్తుంది. దయచేసి దీన్ని ఎవరితోనూ పంచుకోవద్దు."},
    "kn": {"pbw_subject": "{company}ಗೆ ಸ್ವಾಗತ: ನೀವು ಸೇರುವ ಮೊದಲು", "pbw_joining": "ನೀವು ಸೇರುವ ದಿನಾಂಕ: {date}",
           "pbw_documents": "ಲಿಂಕ್‌ನಲ್ಲಿ ಕಳುಹಿಸಬೇಕಾದ ದಾಖಲೆಗಳು:", "pbw_by": "{date} ಒಳಗೆ", "pbw_optional": "ಐಚ್ಛಿಕ",
           "pbw_expiry": "ಈ ಲಿಂಕ್ {date} ವರೆಗೆ ಕೆಲಸ ಮಾಡುತ್ತದೆ. ದಯವಿಟ್ಟು ಇದನ್ನು ಯಾರೊಂದಿಗೂ ಹಂಚಿಕೊಳ್ಳಬೇಡಿ."},
    "bn": {"pbw_subject": "{company}-এ আপনাকে স্বাগতম: যোগ দেওয়ার আগে", "pbw_joining": "আপনার যোগদানের তারিখ: {date}",
           "pbw_documents": "লিংকে যে নথিগুলি পাঠাতে হবে:", "pbw_by": "{date}-এর মধ্যে", "pbw_optional": "ঐচ্ছিক",
           "pbw_expiry": "এই লিংকটি {date} পর্যন্ত কাজ করবে। অনুগ্রহ করে এটি কারও সাথে শেয়ার করবেন না।"},
    "ml": {"pbw_subject": "{company}-ലേക്ക് സ്വാഗതം: ജോയിൻ ചെയ്യുന്നതിന് മുമ്പ്", "pbw_joining": "നിങ്ങൾ ജോയിൻ ചെയ്യുന്ന തീയതി: {date}",
           "pbw_documents": "ലിങ്കിൽ അയയ്ക്കേണ്ട രേഖകൾ:", "pbw_by": "{date}-നകം", "pbw_optional": "ഐച്ഛികം",
           "pbw_expiry": "ഈ ലിങ്ക് {date} വരെ പ്രവർത്തിക്കും. ദയവായി ഇത് ആരുമായും പങ്കിടരുത്."},
    "ur": {"pbw_subject": "{company} میں خوش آمدید: جوائن کرنے سے پہلے", "pbw_joining": "آپ کی جوائننگ کی تاریخ: {date}",
           "pbw_documents": "لنک پر بھیجنے والی دستاویزات:", "pbw_by": "{date} تک", "pbw_optional": "اختیاری",
           "pbw_expiry": "یہ لنک {date} تک کام کرے گا۔ براہ کرم اسے کسی کے ساتھ شیئر نہ کریں۔"},
})


def body(db: Session, c: Candidate, url: str, lang: str) -> str:
    """The e-mail's text: the WhatsApp words with the link, the joining date, the documents owed, the link's end."""
    from app.services import joiner_documents, messaging, preboarding
    day = lambda d: messaging.local_months(f"{d:%d %b %Y}", lang)            # noqa: E731
    lines = [messaging.render(EVENT, lang, {"name": (c.name or "").split(" ")[0], "link": url}), "",
             t(lang, "pbw_joining", date=day(c.joining_date))]
    docs = [r for r in joiner_documents.rows(db, c) if r.status != "waived"]
    if docs:
        lines += ["", t(lang, "pbw_documents")]
        for r in docs:
            extra = [t(lang, "pbw_by", date=day(r.due_date))] if r.due_date else []
            if not r.required:
                extra.append(t(lang, "pbw_optional"))
            lines.append(f"- {r.label}" + (f" ({', '.join(extra)})" if extra else ""))
    lines += ["", t(lang, "pbw_expiry", date=day(preboarding.link_expiry(c).date()))]
    return "\n".join(lines)


def send(db: Session, c: Candidate, url: str) -> str | None:
    """None: no address, or the message is switched off. Never raises: the link was made either way."""
    from app.services import candidates, messaging
    if not (c.email or "").strip() or "@" not in c.email:
        return None
    try:
        if not messaging.settings_of(db)["events"].get(EVENT, True):
            return None
        lang = c.language if c.language in messaging.TEXTS else "en"
        ent = candidates.entity_of(db, c)
        subject = t(lang, "pbw_subject", company=ent.name if ent else "HR")
        log = messaging.notify_email(db, c.email.strip(), EVENT, subject, body(db, c, url, lang), lang=lang,
                                     candidate_id=c.id)
        return log.status
    except Exception as err:  # noqa: BLE001
        db.rollback()
        print(f"[PREBOARDING] welcome e-mail for candidate {c.id} not sent: {err}")
        return "failed"
