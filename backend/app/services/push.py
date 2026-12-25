"""
Web push notifications to phones and browsers (roadmap 34 E1).

  queue(db, ...)          notification_service.notify calls this for every in-app notification;
                          the events in PUSH_EVENTS are sent after the session commits, in the background
  subscribe / unsubscribe a device (the browser's PushSubscription) for the signed-in person
  set_enabled             the person's own on / off switch (Employee.push_enabled)
  send_many               send queued items now (the background worker; tests call it directly)

VAPID keys: VAPID_PUBLIC_KEY + VAPID_PRIVATE_KEY in .env if both are set, else generated once and kept in
app_settings ("push_vapid"), the private key sealed with secretbox. A device whose push service answers
404 / 410 is dropped; one that keeps failing is dropped after MAX_FAILURES. Nothing here ever raises into
the notification or the request that made it.
"""
import base64
import json
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urlsplit

from sqlalchemy import event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.langs import RTL
from app.models.app_setting import AppSetting
from app.models.employee import Employee
from app.models.push import PushSubscription
from app.services import secretbox

log = logging.getLogger("hrms.push")

# Add a key here to push a new event: the notify() events (and, for notify calls without one, categories).
# own_text: the caller already writes the text in the person's language (learning does)
PUSH_EVENTS = {
    "leave_decided":    {"events": ("leave_approved", "leave_rejected")},
    "payslip_ready":    {"events": ("payslip_ready",)},
    "visitor_at_gate":  {"events": ("visitor_at_gate",), "ttl": 900, "urgency": "high"},
    "approval_waiting": {"events": ("approval_waiting",), "categories": ("approval",)},
    "training_due":     {"events": ("training_due", "course_due"), "own_text": True},
    "cctv_alert":       {"events": ("cctv_alert",), "ttl": 900, "urgency": "high"},          # 68
    "exit_update":      {"events": ("exit_update",)},                                       # 69: never names the kind
}

# Used when the in-app text is not already in the person's language. Hindi and Arabic to be checked.
TEXTS = {
    "en": {
        "leave_decided": ("Leave decided", "Your leave request has an answer. Open to see it."),
        "payslip_ready": ("Payslip ready", "Your payslip is ready. Open to see it."),
        "visitor_at_gate": ("A visitor at the gate", "Someone is at the gate to see you. Open to answer."),
        "approval_waiting": ("Waiting for your approval", "A request is waiting for you. Open to decide."),
        "training_due": ("Training due", "You have a training to finish. Open to start."),
        "cctv_alert": ("CCTV alert", "A camera alert needs you. Open to review it."),
        "exit_update": ("Exit update", "There is news about an exit. Open to see it."),
        "test": ("Phone notifications are on", "You will get a message here when something needs you."),
    },
    "hi": {
        "leave_decided": ("छुट्टी पर फ़ैसला", "आपकी छुट्टी की अर्ज़ी पर फ़ैसला हो गया है। देखने के लिए खोलें।"),
        "payslip_ready": ("पे-स्लिप तैयार है", "आपकी वेतन पर्ची तैयार है। देखने के लिए खोलें।"),
        "visitor_at_gate": ("गेट पर आपसे मिलने कोई आया है", "जवाब देने के लिए ऐप खोलें।"),
        "approval_waiting": ("आपकी मंज़ूरी बाकी है", "एक अनुरोध आपका इंतज़ार कर रहा है। फ़ैसला करने के लिए खोलें।"),
        "training_due": ("ट्रेनिंग बाकी है", "आपको एक ट्रेनिंग पूरी करनी है। शुरू करने के लिए खोलें।"),
        "cctv_alert": ("सीसीटीवी अलर्ट", "कैमरे का एक अलर्ट आपका इंतज़ार कर रहा है। देखने के लिए खोलें।"),
        "exit_update": ("एग्ज़िट अपडेट", "एक एग्ज़िट के बारे में नई जानकारी है। देखने के लिए खोलें।"),
        "test": ("फ़ोन सूचनाएँ चालू हैं", "जब किसी काम में आपकी ज़रूरत होगी, आपको यहाँ संदेश मिलेगा।"),
    },
    "ar": {
        "leave_decided": ("تم البت في الإجازة", "تم الرد على طلب إجازتك. افتحه لتراه."),
        "payslip_ready": ("قسيمة الراتب جاهزة", "قسيمة راتبك جاهزة. افتحها لتراها."),
        "visitor_at_gate": ("زائر عند البوابة لمقابلتك", "افتح التطبيق للرد."),
        "approval_waiting": ("بانتظار موافقتك", "هناك طلب بانتظارك. افتحه لتقرر."),
        "training_due": ("تدريب مستحق", "لديك تدريب يجب إكماله. افتحه للبدء."),
        "cctv_alert": ("تنبيه كاميرات المراقبة", "تنبيه من الكاميرا بانتظارك. افتحه لمراجعته."),
        "exit_update": ("تحديث بشأن إنهاء خدمة", "هناك جديد بشأن إنهاء خدمة. افتحه لترى التفاصيل."),
        "test": ("إشعارات الهاتف مفعّلة", "ستصلك رسالة هنا عندما يحتاجك أمر ما."),
    },
    "mr": {
        "leave_decided": ("रजेवर निर्णय झाला", "तुमच्या रजेच्या विनंतीला उत्तर आले आहे. पाहण्यासाठी उघडा."),
        "payslip_ready": ("पेस्लिप तयार आहे", "तुमची पेस्लिप तयार आहे. पाहण्यासाठी उघडा."),
        "visitor_at_gate": ("गेटवर पाहुणे आले आहेत", "तुम्हाला भेटायला गेटवर कोणीतरी आले आहे. उत्तर देण्यासाठी उघडा."),
        "approval_waiting": ("तुमच्या मंजुरीची वाट", "एक विनंती तुमची वाट पाहत आहे. निर्णय घेण्यासाठी उघडा."),
        "training_due": ("ट्रेनिंग बाकी आहे", "तुम्हाला एक ट्रेनिंग पूर्ण करायची आहे. सुरू करण्यासाठी उघडा."),
        "cctv_alert": ("सीसीटीव्ही अलर्ट", "कॅमेऱ्याचा एक अलर्ट तुमची वाट पाहत आहे. पाहण्यासाठी उघडा."),
        "exit_update": ("एक्झिट अपडेट", "एका एक्झिटबद्दल नवीन माहिती आहे. पाहण्यासाठी उघडा."),
        "test": ("फोन सूचना चालू आहेत", "तुमची गरज असेल तेव्हा तुम्हाला इथे मेसेज येईल."),
    },
    "ta": {
        "leave_decided": ("விடுப்பு முடிவானது",
                          "உங்கள் விடுப்புக் கோரிக்கைக்குப் பதில் வந்துள்ளது. பார்க்கத் திறக்கவும்."),
        "payslip_ready": ("பேஸ்லிப் தயார்", "உங்கள் பேஸ்லிப் தயார். பார்க்கத் திறக்கவும்."),
        "visitor_at_gate": ("கேட்டில் ஒரு பார்வையாளர்",
                            "உங்களைப் பார்க்க ஒருவர் கேட்டில் உள்ளார். பதில் சொல்லத் திறக்கவும்."),
        "approval_waiting": ("உங்கள் அனுமதிக்குக் காத்திருக்கிறது",
                             "ஒரு கோரிக்கை உங்களுக்காகக் காத்திருக்கிறது. முடிவு செய்யத் திறக்கவும்."),
        "training_due": ("பயிற்சிக் கெடு", "நீங்கள் முடிக்க வேண்டிய பயிற்சி உள்ளது. தொடங்கத் திறக்கவும்."),
        "cctv_alert": ("சிசிடிவி எச்சரிக்கை", "ஒரு கேமரா எச்சரிக்கை உங்களுக்காகக் காத்திருக்கிறது. பார்க்கத் திறக்கவும்."),
        "exit_update": ("வெளியேற்றம் பற்றிய தகவல்", "ஒரு வெளியேற்றம் பற்றி புதிய தகவல் உள்ளது. பார்க்கத் திறக்கவும்."),
        "test": ("போன் அறிவிப்புகள் இயக்கத்தில் உள்ளன", "உங்கள் கவனம் தேவைப்படும்போது இங்கே செய்தி வரும்."),
    },
    "te": {
        "leave_decided": ("సెలవుపై నిర్ణయం", "మీ సెలవు అభ్యర్థనకు జవాబు వచ్చింది. చూడటానికి తెరవండి."),
        "payslip_ready": ("పేస్లిప్ సిద్ధం", "మీ పేస్లిప్ సిద్ధంగా ఉంది. చూడటానికి తెరవండి."),
        "visitor_at_gate": ("గేట్ దగ్గర సందర్శకులు",
                            "మిమ్మల్ని కలవడానికి ఎవరో గేట్ దగ్గర ఉన్నారు. జవాబు ఇవ్వడానికి తెరవండి."),
        "approval_waiting": ("మీ ఆమోదం కోసం వేచి ఉంది", "ఒక అభ్యర్థన మీ కోసం వేచి ఉంది. నిర్ణయించడానికి తెరవండి."),
        "training_due": ("శిక్షణ గడువు", "మీరు పూర్తి చేయాల్సిన శిక్షణ ఉంది. మొదలుపెట్టడానికి తెరవండి."),
        "cctv_alert": ("సీసీటీవీ హెచ్చరిక", "ఒక కెమెరా హెచ్చరిక మీ కోసం వేచి ఉంది. చూడటానికి తెరవండి."),
        "exit_update": ("నిష్క్రమణ అప్‌డేట్", "ఒక నిష్క్రమణ గురించి కొత్త సమాచారం ఉంది. చూడటానికి తెరవండి."),
        "test": ("ఫోన్ నోటిఫికేషన్‌లు ఆన్‌లో ఉన్నాయి", "మీ అవసరం ఉన్నప్పుడు ఇక్కడ మెసేజ్ వస్తుంది."),
    },
    "kn": {
        "leave_decided": ("ರಜೆಯ ನಿರ್ಧಾರ ಆಗಿದೆ", "ನಿಮ್ಮ ರಜೆ ವಿನಂತಿಗೆ ಉತ್ತರ ಬಂದಿದೆ. ನೋಡಲು ತೆರೆಯಿರಿ."),
        "payslip_ready": ("ಪೇಸ್ಲಿಪ್ ಸಿದ್ಧವಾಗಿದೆ", "ನಿಮ್ಮ ಪೇಸ್ಲಿಪ್ ಸಿದ್ಧವಾಗಿದೆ. ನೋಡಲು ತೆರೆಯಿರಿ."),
        "visitor_at_gate": ("ಗೇಟ್‌ನಲ್ಲಿ ಸಂದರ್ಶಕರು", "ನಿಮ್ಮನ್ನು ಭೇಟಿ ಮಾಡಲು ಯಾರೋ ಗೇಟ್‌ನಲ್ಲಿದ್ದಾರೆ. ಉತ್ತರಿಸಲು ತೆರೆಯಿರಿ."),
        "approval_waiting": ("ನಿಮ್ಮ ಒಪ್ಪಿಗೆಗಾಗಿ ಕಾಯುತ್ತಿದೆ", "ಒಂದು ವಿನಂತಿ ನಿಮಗಾಗಿ ಕಾಯುತ್ತಿದೆ. ನಿರ್ಧರಿಸಲು ತೆರೆಯಿರಿ."),
        "training_due": ("ತರಬೇತಿ ಬಾಕಿ ಇದೆ", "ನೀವು ಮುಗಿಸಬೇಕಾದ ತರಬೇತಿ ಇದೆ. ಶುರು ಮಾಡಲು ತೆರೆಯಿರಿ."),
        "cctv_alert": ("ಸಿಸಿಟಿವಿ ಎಚ್ಚರಿಕೆ", "ಒಂದು ಕ್ಯಾಮೆರಾ ಎಚ್ಚರಿಕೆ ನಿಮಗಾಗಿ ಕಾಯುತ್ತಿದೆ. ನೋಡಲು ತೆರೆಯಿರಿ."),
        "exit_update": ("ನಿರ್ಗಮನ ಅಪ್‌ಡೇಟ್", "ಒಂದು ನಿರ್ಗಮನದ ಬಗ್ಗೆ ಹೊಸ ಮಾಹಿತಿ ಇದೆ. ನೋಡಲು ತೆರೆಯಿರಿ."),
        "test": ("ಫೋನ್ ನೋಟಿಫಿಕೇಶನ್‌ಗಳು ಆನ್ ಆಗಿವೆ", "ನಿಮ್ಮಿಂದ ಏನಾದರೂ ಬೇಕಾದಾಗ ಇಲ್ಲಿ ಸಂದೇಶ ಬರುತ್ತದೆ."),
    },
    "bn": {
        "leave_decided": ("ছুটির সিদ্ধান্ত হয়েছে", "আপনার ছুটির অনুরোধের উত্তর এসেছে। দেখতে খুলুন।"),
        "payslip_ready": ("পে-স্লিপ তৈরি", "আপনার পে-স্লিপ তৈরি। দেখতে খুলুন।"),
        "visitor_at_gate": ("গেটে একজন ভিজিটর", "আপনার সাথে দেখা করতে কেউ গেটে এসেছেন। উত্তর দিতে খুলুন।"),
        "approval_waiting": ("আপনার অনুমোদনের অপেক্ষায়", "একটা অনুরোধ আপনার অপেক্ষায়। সিদ্ধান্ত নিতে খুলুন।"),
        "training_due": ("ট্রেনিং বাকি", "আপনার একটা ট্রেনিং শেষ করতে হবে। শুরু করতে খুলুন।"),
        "cctv_alert": ("সিসিটিভি সতর্কতা", "একটি ক্যামেরা সতর্কতা আপনার অপেক্ষায়। দেখতে খুলুন।"),
        "exit_update": ("প্রস্থান সংক্রান্ত খবর", "একটি প্রস্থান নিয়ে নতুন খবর আছে। দেখতে খুলুন।"),
        "test": ("ফোনে নোটিফিকেশন চালু আছে", "আপনার কিছু দরকার হলে এখানে মেসেজ পাবেন।"),
    },
    "ml": {
        "leave_decided": ("ലീവിൽ തീരുമാനമായി", "നിങ്ങളുടെ ലീവ് അപേക്ഷയിൽ തീരുമാനമായി. കാണാൻ തുറക്കൂ."),
        "payslip_ready": ("പേസ്ലിപ്പ് തയ്യാർ", "നിങ്ങളുടെ പേസ്ലിപ്പ് തയ്യാറാണ്. കാണാൻ തുറക്കൂ."),
        "visitor_at_gate": ("ഗേറ്റിൽ നിങ്ങളെ കാണാൻ ഒരാൾ", "നിങ്ങളെ കാണാൻ ഒരാൾ ഗേറ്റിൽ ഉണ്ട്. മറുപടി നൽകാൻ തുറക്കൂ."),
        "approval_waiting": ("നിങ്ങളുടെ അംഗീകാരത്തിനായി കാത്തിരിക്കുന്നു",
                             "ഒരു അപേക്ഷ നിങ്ങളെ കാത്തിരിക്കുന്നു. തീരുമാനിക്കാൻ തുറക്കൂ."),
        "training_due": ("പരിശീലനം ബാക്കി", "നിങ്ങൾക്ക് ഒരു പരിശീലനം പൂർത്തിയാക്കാനുണ്ട്. തുടങ്ങാൻ തുറക്കൂ."),
        "cctv_alert": ("സിസിടിവി മുന്നറിയിപ്പ്", "ഒരു ക്യാമറ മുന്നറിയിപ്പ് നിങ്ങളെ കാത്തിരിക്കുന്നു. കാണാൻ തുറക്കുക."),
        "exit_update": ("വിടുതൽ അപ്‌ഡേറ്റ്", "ഒരു വിടുതലിനെക്കുറിച്ച് പുതിയ വിവരമുണ്ട്. കാണാൻ തുറക്കുക."),
        "test": ("ഫോൺ അറിയിപ്പുകൾ ഓണാണ്", "നിങ്ങളെ ആവശ്യമുള്ള എന്തെങ്കിലും വന്നാൽ ഇവിടെ മെസേജ് കിട്ടും."),
    },
    "ur": {
        "leave_decided": ("چھٹی پر فیصلہ", "آپ کی چھٹی کی درخواست کا جواب آ گیا ہے۔ دیکھنے کے لیے کھولیں۔"),
        "payslip_ready": ("پے سلپ تیار ہے", "آپ کی پے سلپ تیار ہے۔ دیکھنے کے لیے کھولیں۔"),
        "visitor_at_gate": ("گیٹ پر کوئی ملنے آیا ہے", "کوئی آپ سے ملنے گیٹ پر ہے۔ جواب دینے کے لیے کھولیں۔"),
        "approval_waiting": ("آپ کی منظوری کا انتظار", "ایک درخواست آپ کا انتظار کر رہی ہے۔ فیصلے کے لیے کھولیں۔"),
        "training_due": ("ٹریننگ باقی ہے", "آپ کو ایک ٹریننگ مکمل کرنی ہے۔ شروع کرنے کے لیے کھولیں۔"),
        "cctv_alert": ("سی سی ٹی وی الرٹ", "کیمرے کا ایک الرٹ آپ کا منتظر ہے۔ دیکھنے کے لیے کھولیں۔"),
        "exit_update": ("ملازمت چھوڑنے کی اپ ڈیٹ", "ملازمت چھوڑنے کے ایک معاملے میں نئی خبر ہے۔ دیکھنے کے لیے کھولیں۔"),
        "test": ("فون نوٹیفکیشن چالو ہیں", "جب کسی کام میں آپ کی ضرورت ہو گی تو آپ کو یہاں پیغام ملے گا۔"),
    },
}

VAPID_KEY = "push_vapid"
QUEUE_KEY = "push_queue"
TTL = 86400
MAX_FAILURES = 8
MAX_DEVICES = 10
# Push services of Chrome / Android, Safari / iPhone, Firefox and Edge; the server posts only to these
PUSH_HOSTS = ("fcm.googleapis.com", "android.googleapis.com", "push.apple.com", "push.services.mozilla.com",
              "notify.windows.com")
_B64 = re.compile(r"^[A-Za-z0-9_-]+={0,2}$")
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="push")


# ─────────────────────────────────────────────────────────────── which notifications push

def push_key(event_name: str | None, category: str | None) -> str | None:
    """The PUSH_EVENTS key for a notification, or None. A notification with an event not listed is not pushed."""
    for key, rule in PUSH_EVENTS.items():
        if event_name and event_name in rule.get("events", ()):
            return key
    if event_name:
        return None
    for key, rule in PUSH_EVENTS.items():
        if category and category in rule.get("categories", ()):
            return key
    return None


def queue(db: Session, employee_id: int, event_name: str | None, category: str | None, title: str,
          message: str | None, link: str | None, localized: bool = False) -> None:
    """Keep a push for after the commit (dropped on rollback). Never raises."""
    try:
        key = push_key(event_name, category)
        if key is None or not employee_id:
            return
        db.info.setdefault(QUEUE_KEY, []).append({
            "employee_id": employee_id, "key": key, "title": title, "body": message or "",
            "url": link or "/", "localized": localized})
    except Exception as err:          # noqa: BLE001
        log.warning("push not queued: %s", type(err).__name__)


@event.listens_for(Session, "after_commit")
def _after_commit(session):
    items = session.info.pop(QUEUE_KEY, None)
    if items:
        try:
            bind = session.get_bind()
        except Exception:             # noqa: BLE001
            bind = None
        _spawn(items, bind)


@event.listens_for(Session, "after_rollback")
def _after_rollback(session):
    session.info.pop(QUEUE_KEY, None)


def _engine():
    from app.core.database import engine
    return engine


def _spawn(items: list[dict], bind=None) -> None:
    try:
        if bind is not None and bind is not _engine():
            return                    # another database (the unit tests' own): the worker can't read it
        _pool.submit(_work, items)
    except Exception as err:          # noqa: BLE001
        log.warning("push not started: %s", type(err).__name__)


def _work(items: list[dict]) -> None:
    from app.core.database import SessionLocal
    db = SessionLocal()
    try:
        send_many(db, items)
    except Exception as err:          # noqa: BLE001
        db.rollback()
        log.warning("push failed: %s", type(err).__name__)
    finally:
        db.close()


# ─────────────────────────────────────────────────────────────── VAPID keys

def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _new_keys() -> tuple[str, str]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return _b64(public), _b64(key.private_numbers().private_value.to_bytes(32, "big"))


def vapid_keys(db: Session, _again: bool = True) -> tuple[str, str]:
    """(public, private), both base64url. Made once; the private key never leaves the server."""
    env_pub, env_priv = os.environ.get("VAPID_PUBLIC_KEY", "").strip(), os.environ.get("VAPID_PRIVATE_KEY", "").strip()
    if env_pub and env_priv:
        return env_pub, env_priv
    row = db.get(AppSetting, VAPID_KEY)
    if row is not None and row.value:
        try:
            saved = json.loads(row.value)
            private = secretbox.open_(saved.get("private"))
            if private and saved.get("public"):
                return saved["public"], private
        except ValueError:
            pass
    public, private = _new_keys()
    value = json.dumps({"public": public, "private": secretbox.seal(private), "created": datetime.utcnow().isoformat()})
    if row is None:
        db.add(AppSetting(key=VAPID_KEY, value=value))
        try:
            db.commit()
        except IntegrityError:          # another worker made them first
            db.rollback()
            if _again:
                return vapid_keys(db, _again=False)
            raise
    else:
        # unreadable (SECRET_KEY changed): devices signed up with the old key can't be reached any more
        row.value = value
        db.query(PushSubscription).execution_options(skip_scope=True).delete(synchronize_session=False)
        db.commit()
    return public, private


def public_key(db: Session) -> str:
    return vapid_keys(db)[0]


def _subject() -> str:
    from app.core.config import settings
    s = os.environ.get("VAPID_SUBJECT", "").strip()
    if s:
        return s
    url = (getattr(settings, "PUBLIC_APP_URL", "") or "").strip()
    if url.startswith("https://"):
        return url.rstrip("/")
    mail = (getattr(settings, "COMPANY_EMAIL", "") or getattr(settings, "HR_ALERT_EMAIL", "") or "").strip()
    return f"mailto:{mail}" if mail else "mailto:hr@example.com"


def available() -> bool:
    try:
        import pywebpush  # noqa: F401
        return True
    except Exception:                 # noqa: BLE001
        return False


# ─────────────────────────────────────────────────────────────── devices

def endpoint_ok(url: str | None) -> bool:
    if not url or not isinstance(url, str) or len(url) > 1000:
        return False
    try:
        u = urlsplit(url)
        port = u.port
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    extra = tuple(h.strip().lower() for h in os.environ.get("PUSH_EXTRA_HOSTS", "").split(",") if h.strip())
    return (u.scheme == "https" and port in (None, 443) and not u.username
            and any(host == h or host.endswith("." + h) for h in PUSH_HOSTS + extra))


def _key_ok(value, size: int) -> bool:
    if not isinstance(value, str) or not _B64.match(value) or len(value) > 200:
        return False
    try:
        return len(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))) == size
    except ValueError:
        return False


def subscribe(db: Session, emp: Employee, endpoint: str, p256dh: str, auth: str, user_agent: str | None = None,
              enable: bool = True) -> PushSubscription:
    """This device gets the person's pushes (a device signed up by someone else before moves to them).
    enable: also turn the person's switch on (False when the app only re-syncs the device)."""
    if not endpoint_ok(endpoint):
        raise ValueError("This browser's push service is not supported")
    if not _key_ok(p256dh, 65) or not _key_ok(auth, 16):
        raise ValueError("The device's push keys are not valid")
    sub = (db.query(PushSubscription).execution_options(skip_scope=True)
           .filter(PushSubscription.endpoint == endpoint).first())
    if sub is None:
        sub = PushSubscription(endpoint=endpoint, employee_id=emp.id, p256dh=p256dh, auth=auth)
        db.add(sub)
    sub.employee_id, sub.p256dh, sub.auth, sub.failures = emp.id, p256dh, auth, 0
    sub.user_agent = (user_agent or "")[:300] or None
    if enable:
        emp.push_enabled = True
    db.flush()
    mine = (db.query(PushSubscription).execution_options(skip_scope=True).filter(PushSubscription.employee_id == emp.id)
            .order_by(PushSubscription.created_at.desc(), PushSubscription.id.desc()).all())
    for old in mine[MAX_DEVICES:]:
        db.delete(old)
    db.commit()
    return sub


def unsubscribe(db: Session, emp: Employee, endpoint: str | None) -> int:
    n = (db.query(PushSubscription)
         .filter(PushSubscription.employee_id == emp.id, PushSubscription.endpoint == endpoint)
         .delete(synchronize_session=False))
    db.commit()
    return n


def set_enabled(db: Session, emp: Employee, on: bool) -> None:
    emp.push_enabled = bool(on)
    db.commit()


def devices(db: Session, emp: Employee) -> list[PushSubscription]:
    return (db.query(PushSubscription).execution_options(skip_scope=True).filter(PushSubscription.employee_id == emp.id)
            .order_by(PushSubscription.created_at.desc()).all())


# ─────────────────────────────────────────────────────────────── sending

def _cut(text: str, n: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def payload(item: dict, lang: str | None) -> dict:
    """The short message for one person: title, body, url, in their language."""
    title, body = item.get("title") or "", item.get("body") or ""
    local = TEXTS.get(lang or "")
    own = item.get("localized") or PUSH_EVENTS.get(item["key"], {}).get("own_text")
    if lang not in (None, "", "en") and not own and local and item["key"] in local:
        title, body = local[item["key"]]
    elif not title and item["key"] in TEXTS["en"]:
        title, body = TEXTS["en"][item["key"]]
    out = {"title": _cut(title, 80), "body": _cut(body, 180), "url": item.get("url") or "/"}
    if lang:
        out["lang"] = lang
    if lang in RTL:
        out["dir"] = "rtl"
    return out


def send_later(items: list[dict]) -> None:
    if items:
        _spawn(items)


def send_many(db: Session, items: list[dict], webpush=None) -> dict:
    """Send each item to its person's devices. webpush: pywebpush.webpush (tests pass a fake one)."""
    out = {"sent": 0, "dropped": 0, "failed": 0}
    ids = {i["employee_id"] for i in items}
    if not ids:
        return out
    people = {e.id: e for e in db.query(Employee).execution_options(skip_scope=True)
              .filter(Employee.id.in_(ids), Employee.push_enabled.is_(True))}
    if not people:
        return out
    subs: dict[int, list[PushSubscription]] = {}
    for s in (db.query(PushSubscription).execution_options(skip_scope=True)
              .filter(PushSubscription.employee_id.in_(list(people)))):
        subs.setdefault(s.employee_id, []).append(s)
    if not subs:
        return out
    if webpush is None:
        try:
            from pywebpush import webpush
        except Exception:             # noqa: BLE001
            log.warning("pywebpush is not installed: no push sent")
            return out
    _, private = vapid_keys(db)
    subject = _subject()
    gone: set[int] = set()
    for item in items:
        emp = people.get(item["employee_id"])
        if emp is None:
            continue
        rule = PUSH_EVENTS.get(item["key"], {})
        data = json.dumps(payload(item, emp.language), ensure_ascii=False)
        for sub in subs.get(emp.id, []):
            if sub.id in gone:
                continue
            try:
                webpush(subscription_info={"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
                        data=data, vapid_private_key=private, vapid_claims={"sub": subject},
                        ttl=rule.get("ttl", TTL), headers={"Urgency": rule.get("urgency", "normal")}, timeout=10)
                sub.last_ok_at, sub.failures = datetime.utcnow(), 0
                out["sent"] += 1
            except Exception as err:  # noqa: BLE001
                status = getattr(getattr(err, "response", None), "status_code", None)
                sub.failures = (sub.failures or 0) + 1
                if status in (404, 410) or sub.failures >= MAX_FAILURES:
                    gone.add(sub.id)
                    db.delete(sub)
                    out["dropped"] += 1
                else:
                    out["failed"] += 1
                    log.info("push to device %s failed: %s %s", sub.id, type(err).__name__, status or "")
    db.commit()
    return out
