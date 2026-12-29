"""
Phase 17 C: consent (DPDP Act 2023), "my data", legal holds and the breach log.

  Consent    No notice is in force until HR publishes one (so demo stacks and tests aren't blocked).
             After that everyone is asked once per version, in their language; "I agree" is kept with the
             date, the version and the optional purposes chosen. A new version asks again; archiving the
             notice in force stops asking.
             Withdrawing: WhatsApp -> whatsapp_opt_in off; the directory phone -> hidden; attendance by face
             and location -> HR is told to offer another way to punch (PIN or kiosk). Employment and payroll
             can't be withdrawn while employed (the law needs them).
  My data    a ZIP of everything held about me (JSON + my own files), a few times a day, audited
  Holds      a legal hold stops the retention job (services/retention.py) for one person
  Breaches   HR's log of incidents: who was affected and when the Board and the people were told
"""
import json
import logging
import os
import tempfile
import zipfile
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.langs import CONTENT_LANGS, LANGS
from app.core.permissions import hr_role_of
from app.models.employee import Employee
from app.models.privacy import ConsentNotice, ConsentRecord, DataBreach, LegalHold
from app.services.audit_service import log_action

log = logging.getLogger(__name__)
EXPORTS_PER_DAY = 3


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _iso(d) -> str | None:
    if d is None:
        return None
    return d.isoformat() + ("Z" if isinstance(d, datetime) and d.tzinfo is None else "")


# ─────────────────────────────────────────────────────────────── the ready-made notice

DRAFT_TITLE = {"en": "How we use your personal data",
               "hi": "हम आपके व्यक्तिगत डेटा का उपयोग कैसे करते हैं",
               "ar": "كيف نستخدم بياناتك الشخصية",
               "mr": "आम्ही तुमचा वैयक्तिक डेटा कसा वापरतो",
               "ta": "உங்கள் தனிப்பட்ட தரவை நாங்கள் எப்படிப் பயன்படுத்துகிறோம்",
               "te": "మీ వ్యక్తిగత సమాచారాన్ని మేము ఎలా వాడుతాం",
               "kn": "ನಿಮ್ಮ ವೈಯಕ್ತಿಕ ಡೇಟಾವನ್ನು ನಾವು ಹೇಗೆ ಬಳಸುತ್ತೇವೆ",
               "bn": "আমরা আপনার ব্যক্তিগত তথ্য কীভাবে ব্যবহার করি",
               "ml": "നിങ്ങളുടെ വ്യക്തിഗത വിവരങ്ങൾ ഞങ്ങൾ എങ്ങനെ ഉപയോഗിക്കുന്നു",
               "ur": "ہم آپ کا ذاتی ڈیٹا کیسے استعمال کرتے ہیں"}
DRAFT_BODY = {
    "en": ("Your employer keeps the personal data below to employ and pay you, as allowed by India's Digital "
           "Personal Data Protection Act 2023 and the data protection laws of the Gulf countries. We keep it only "
           "as long as the law needs, and we never sell it. You can download everything we hold about you from "
           "Privacy, ask for a correction from My profile, and withdraw an optional choice at any time. "
           "Questions: talk to HR."),
    "hi": ("आपकी कंपनी आपको नौकरी और वेतन देने के लिए नीचे दी गई निजी जानकारी रखती है, जैसा कि भारत के "
           "डिजिटल व्यक्तिगत डेटा संरक्षण अधिनियम 2023 और खाड़ी देशों के डेटा कानूनों में अनुमति है। हम इसे "
           "केवल उतने समय तक रखते हैं जितना कानून में ज़रूरी है, और इसे कभी नहीं बेचते। आप 'गोपनीयता' से अपने बारे में "
           "रखा गया सारा डेटा डाउनलोड कर सकते हैं, 'मेरी प्रोफ़ाइल' से सुधार माँग सकते हैं, और अपनी मर्ज़ी से दी गई कोई भी सहमति "
           "कभी भी वापस ले सकते हैं। सवाल हों तो HR से बात करें।"),
    "ar": ("يحتفظ صاحب العمل بالبيانات الشخصية أدناه لتوظيفك ودفع راتبك، وفقاً لقانون حماية البيانات الشخصية الرقمية "
           "في الهند لعام 2023 وقوانين حماية البيانات في دول الخليج. نحتفظ بها فقط للمدة التي يتطلبها القانون، ولا نبيعها "
           "أبداً. يمكنك تنزيل كل ما نحتفظ به عنك من صفحة الخصوصية، وطلب تصحيح من ملفي الشخصي، وسحب أي موافقة اختيارية "
           "في أي وقت. للأسئلة: تحدث إلى الموارد البشرية."),
    "mr": ("भारताचा डिजिटल पर्सनल डेटा प्रोटेक्शन ॲक्ट 2023 आणि आखाती देशांचे डेटा संरक्षण कायदे यांनी परवानगी "
           "दिल्याप्रमाणे, तुम्हाला नोकरी देण्यासाठी आणि पगार देण्यासाठी तुमची कंपनी खालील वैयक्तिक माहिती ठेवते. "
           "कायद्याला गरज आहे तेवढाच काळ आम्ही ती ठेवतो, आणि ती कधीच विकत नाही. आमच्याकडे तुमच्याबद्दल असलेले "
           "सर्व \"गोपनीयता\" मधून डाउनलोड करू शकता, \"माझी प्रोफाइल\" मधून दुरुस्ती मागू शकता, आणि कोणताही "
           "ऐच्छिक पर्याय कधीही मागे घेऊ शकता. प्रश्न असल्यास: HR शी बोला."),
    "ta": ("இந்தியாவின் டிஜிட்டல் தனிப்பட்ட தரவுப் பாதுகாப்புச் சட்டம் 2023 மற்றும் வளைகுடா நாடுகளின் தரவுப் "
           "பாதுகாப்புச் சட்டங்கள் அனுமதிக்கும்படி, உங்களுக்கு வேலை தரவும் சம்பளம் தரவும் உங்கள் நிறுவனம் கீழே "
           "உள்ள தனிப்பட்ட தரவை வைத்திருக்கிறது. சட்டம் தேவைப்படும் காலம் வரை மட்டுமே வைத்திருப்போம், ஒருபோதும் "
           "விற்க மாட்டோம். உங்களைப் பற்றி எங்களிடம் உள்ள எல்லாவற்றையும் தனியுரிமை பகுதியில் பதிவிறக்கலாம், என் "
           "சுயவிவரத்தில் திருத்தம் கேட்கலாம், விருப்பத் தேர்வை எப்போது வேண்டுமானாலும் திரும்பப் பெறலாம். "
           "கேள்விகள்: HR-இடம் பேசுங்கள்."),
    "te": ("మిమ్మల్ని ఉద్యోగంలో ఉంచడానికి, జీతం చెల్లించడానికి మీ యజమాని కింది వ్యక్తిగత సమాచారాన్ని ఉంచుకుంటారు. "
           "భారతదేశ డిజిటల్ వ్యక్తిగత డేటా రక్షణ చట్టం 2023, గల్ఫ్ దేశాల డేటా రక్షణ చట్టాలు దీనికి అనుమతిస్తాయి. "
           "చట్టం కోరినంత కాలం మాత్రమే దీన్ని ఉంచుతాం, ఎప్పుడూ అమ్మము. మీ గురించి మా దగ్గర ఉన్నదంతా 'గోప్యత' "
           "నుండి డౌన్‌లోడ్ చేసుకోవచ్చు, 'నా ప్రొఫైల్' నుండి సవరణ అడగవచ్చు, ఐచ్ఛిక ఎంపికను ఎప్పుడైనా వెనక్కి "
           "తీసుకోవచ్చు. ప్రశ్నలుంటే: HRతో మాట్లాడండి."),
    "kn": ("ಭಾರತದ ಡಿಜಿಟಲ್ ವೈಯಕ್ತಿಕ ಡೇಟಾ ಸಂರಕ್ಷಣಾ ಕಾಯ್ದೆ 2023 ಮತ್ತು ಗಲ್ಫ್ ದೇಶಗಳ ಡೇಟಾ ಸಂರಕ್ಷಣಾ ಕಾನೂನುಗಳು "
           "ಅನುಮತಿಸುವಂತೆ, ನಿಮ್ಮನ್ನು ಕೆಲಸಕ್ಕೆ ಇಟ್ಟುಕೊಳ್ಳಲು ಮತ್ತು ಸಂಬಳ ನೀಡಲು ನಿಮ್ಮ ಉದ್ಯೋಗದಾತರು ಕೆಳಗಿನ ವೈಯಕ್ತಿಕ "
           "ಡೇಟಾವನ್ನು ಇಟ್ಟುಕೊಳ್ಳುತ್ತಾರೆ. ಕಾನೂನಿಗೆ ಬೇಕಾದಷ್ಟು ಕಾಲ ಮಾತ್ರ ಇಟ್ಟುಕೊಳ್ಳುತ್ತೇವೆ, ಮತ್ತು ಅದನ್ನು ಎಂದಿಗೂ "
           "ಮಾರಾಟ ಮಾಡುವುದಿಲ್ಲ. ನಿಮ್ಮ ಬಗ್ಗೆ ನಮ್ಮಲ್ಲಿರುವ ಎಲ್ಲವನ್ನೂ ಗೌಪ್ಯತೆ ವಿಭಾಗದಿಂದ ಡೌನ್‌ಲೋಡ್ ಮಾಡಬಹುದು, ನನ್ನ "
           "ಪ್ರೊಫೈಲ್‌ನಿಂದ ತಿದ್ದುಪಡಿ ಕೇಳಬಹುದು, ಮತ್ತು ಐಚ್ಛಿಕ ಆಯ್ಕೆಯನ್ನು ಯಾವಾಗ ಬೇಕಾದರೂ ಹಿಂಪಡೆಯಬಹುದು. "
           "ಪ್ರಶ್ನೆಗಳಿದ್ದರೆ: HR ಜೊತೆ ಮಾತನಾಡಿ."),
    "bn": ("আপনাকে কাজে রাখা আর বেতন দেওয়ার জন্য আপনার নিয়োগকর্তা নিচের ব্যক্তিগত তথ্য রাখেন, যা ভারতের Digital "
           "Personal Data Protection Act 2023 আর উপসাগরীয় দেশগুলোর তথ্য সুরক্ষা আইন অনুযায়ী অনুমোদিত। আইন যতদিন "
           "চায় শুধু ততদিনই আমরা এগুলো রাখি, আর কখনও বিক্রি করি না। আপনার সম্পর্কে আমাদের কাছে যা আছে সব "
           "গোপনীয়তা থেকে ডাউনলোড করতে পারেন, আমার প্রোফাইল থেকে সংশোধন চাইতে পারেন, আর যেকোনো সময় কোনো ঐচ্ছিক "
           "সম্মতি তুলে নিতে পারেন। প্রশ্ন থাকলে: HR-এর সাথে কথা বলুন।"),
    "ml": ("നിങ്ങളെ ജോലിക്കെടുക്കാനും ശമ്പളം നൽകാനുമായി താഴെ പറയുന്ന വ്യക്തിഗത വിവരങ്ങൾ നിങ്ങളുടെ കമ്പനി "
           "സൂക്ഷിക്കുന്നു. ഇന്ത്യയുടെ ഡിജിറ്റൽ പേഴ്സണൽ ഡാറ്റ പ്രൊട്ടക്ഷൻ ആക്ട് 2023-ഉം ഗൾഫ് രാജ്യങ്ങളിലെ ഡാറ്റ "
           "സംരക്ഷണ നിയമങ്ങളും അനുവദിക്കുന്ന പ്രകാരമാണിത്. നിയമം ആവശ്യപ്പെടുന്ന കാലത്തോളം മാത്രമേ ഞങ്ങൾ ഇത് "
           "സൂക്ഷിക്കൂ, ഒരിക്കലും വിൽക്കില്ല. നിങ്ങളെക്കുറിച്ച് ഞങ്ങളുടെ കൈയിലുള്ള എല്ലാം 'സ്വകാര്യത'യിൽ നിന്ന് "
           "ഡൗൺലോഡ് ചെയ്യാം, 'എന്റെ പ്രൊഫൈൽ'-ൽ നിന്ന് തിരുത്തൽ ആവശ്യപ്പെടാം, നിർബന്ധമില്ലാത്ത ഏത് സമ്മതവും എപ്പോൾ "
           "വേണമെങ്കിലും പിൻവലിക്കാം. സംശയങ്ങൾക്ക് HR-നോട് സംസാരിക്കൂ."),
    "ur": ("آپ کا آجر نیچے دیا گیا ذاتی ڈیٹا آپ کو ملازمت دینے اور تنخواہ دینے کے لیے رکھتا ہے، جیسا کہ بھارت کے "
           "Digital Personal Data Protection Act 2023 اور خلیجی ملکوں کے ڈیٹا تحفظ کے قوانین اجازت دیتے ہیں۔ ہم "
           "اسے صرف اتنی دیر رکھتے ہیں جتنی قانون کو ضرورت ہے، اور اسے کبھی بیچتے نہیں۔ آپ \"رازداری\" سے اپنے "
           "بارے میں ہمارا رکھا ہوا سب کچھ ڈاؤن لوڈ کر سکتے ہیں، \"میری پروفائل\" سے درستگی مانگ سکتے ہیں، اور "
           "کسی بھی اختیاری انتخاب کو کسی بھی وقت واپس لے سکتے ہیں۔ سوال ہوں تو HR سے بات کریں۔"),
}
DRAFT_PURPOSES = [
    {"key": "employment", "required": True, "withdrawable": False,
     "label": {"en": "Employment records: your name, contact details, job, documents and leave",
               "hi": "रोज़गार रिकॉर्ड: आपका नाम, संपर्क विवरण, नौकरी, दस्तावेज़ और छुट्टी",
               "ar": "سجلات التوظيف: اسمك وبيانات الاتصال والوظيفة والمستندات والإجازات",
               "mr": "नोकरीचे रेकॉर्ड: तुमचे नाव, संपर्काची माहिती, नोकरी, कागदपत्रे आणि रजा",
               "ta": "வேலைப் பதிவுகள்: உங்கள் பெயர், தொடர்பு விவரங்கள், வேலை, ஆவணங்கள், விடுப்பு",
               "te": "ఉద్యోగ రికార్డులు: మీ పేరు, సంప్రదింపు వివరాలు, ఉద్యోగం, డాక్యుమెంట్లు, సెలవులు",
               "kn": "ಉದ್ಯೋಗ ದಾಖಲೆಗಳು: ನಿಮ್ಮ ಹೆಸರು, ಸಂಪರ್ಕ ವಿವರಗಳು, ಕೆಲಸ, ದಾಖಲೆಗಳು ಮತ್ತು ರಜೆ",
               "bn": "চাকরির রেকর্ড: আপনার নাম, যোগাযোগের তথ্য, কাজ, ডকুমেন্ট আর ছুটি",
               "ml": "ജോലി രേഖകൾ: നിങ്ങളുടെ പേര്, ബന്ധപ്പെടാനുള്ള വിവരങ്ങൾ, ജോലി, ഡോക്യുമെന്റുകൾ, ലീവ്",
               "ur": "ملازمت کا ریکارڈ: آپ کا نام، رابطے کی تفصیلات، نوکری، دستاویزات اور چھٹیاں"}},
    {"key": "attendance", "required": True, "withdrawable": True,
     "label": {"en": "Attendance by face (cameras, selfie) and location when you punch",
               "hi": "हाज़िरी के लिए चेहरा (कैमरा, सेल्फ़ी) और पंच करते समय आपकी लोकेशन",
               "ar": "الحضور عبر الوجه (الكاميرات، الصورة الذاتية) والموقع عند تسجيل الحضور",
               "mr": "चेहऱ्याने हजेरी (कॅमेरे, सेल्फी) आणि पंच करताना लोकेशन",
               "ta": "முகம் மூலம் வருகை (கேமராக்கள், செல்ஃபி) மற்றும் பஞ்ச் செய்யும்போது இருப்பிடம்",
               "te": "ముఖంతో హాజరు (కెమెరాలు, సెల్ఫీ), పంచ్ చేసేటప్పుడు లొకేషన్",
               "kn": "ಮುಖದ ಮೂಲಕ ಹಾಜರಾತಿ (ಕ್ಯಾಮೆರಾಗಳು, ಸೆಲ್ಫಿ) ಮತ್ತು ಪಂಚ್ ಮಾಡುವಾಗ ಲೊಕೇಶನ್",
               "bn": "পাঞ্চ করার সময় মুখ দেখে হাজিরা (ক্যামেরা, সেলফি) আর লোকেশন",
               "ml": "മുഖം വഴിയുള്ള ഹാജർ (ക്യാമറകൾ, സെൽഫി), പഞ്ച് ചെയ്യുമ്പോഴുള്ള ലൊക്കേഷൻ",
               "ur": "پنچ کے وقت چہرے سے حاضری (کیمرے، سیلفی) اور لوکیشن"}},
    {"key": "payroll", "required": True, "withdrawable": False,
     "label": {"en": "Payroll and statutory: salary, bank account, PF / ESI / tax numbers",
               "hi": "वेतन और सरकारी नियम: वेतन, बैंक खाता, PF / ESI / टैक्स नंबर",
               "ar": "الرواتب والالتزامات القانونية: الراتب والحساب البنكي وأرقام التأمينات والضرائب",
               "mr": "पगार आणि सरकारी नियम: पगार, बँक खाते, PF / ESI / कर नंबर",
               "ta": "சம்பளம், சட்டப்படியானவை: சம்பளம், வங்கிக் கணக்கு, PF / ESI / வரி எண்கள்",
               "te": "జీతం, చట్టబద్ధ వివరాలు: జీతం, బ్యాంక్ ఖాతా, PF / ESI / పన్ను నంబర్లు",
               "kn": "ಪೇರೋಲ್ ಮತ್ತು ಶಾಸನಬದ್ಧ: ಸಂಬಳ, ಬ್ಯಾಂಕ್ ಖಾತೆ, PF / ESI / ತೆರಿಗೆ ಸಂಖ್ಯೆಗಳು",
               "bn": "পে-রোল আর আইনি বিষয়: বেতন, ব্যাংক অ্যাকাউন্ট, PF / ESI / ট্যাক্স নম্বর",
               "ml": "ശമ്പളവും നിയമപരമായ കാര്യങ്ങളും: ശമ്പളം, ബാങ്ക് അക്കൗണ്ട്, PF / ESI / നികുതി നമ്പറുകൾ",
               "ur": "پے رول اور قانونی: تنخواہ، بینک اکاؤنٹ، PF / ESI / ٹیکس نمبر"}},
    {"key": "whatsapp", "required": False, "withdrawable": True,
     "label": {"en": "WhatsApp messages about your shifts, leave and pay (optional)",
               "hi": "आपकी शिफ़्ट, छुट्टी और वेतन के बारे में WhatsApp संदेश (वैकल्पिक)",
               "ar": "رسائل واتساب حول نوباتك وإجازاتك وراتبك (اختياري)",
               "mr": "तुमच्या शिफ्ट, रजा आणि पगाराबद्दल WhatsApp मेसेज (ऐच्छिक)",
               "ta": "உங்கள் ஷிஃப்ட், விடுப்பு, சம்பளம் பற்றிய WhatsApp செய்திகள் (விருப்பம்)",
               "te": "మీ షిఫ్ట్‌లు, సెలవు, జీతం గురించి WhatsApp మెసేజ్‌లు (ఐచ్ఛికం)",
               "kn": "ನಿಮ್ಮ ಶಿಫ್ಟ್, ರಜೆ ಮತ್ತು ಸಂಬಳದ ಬಗ್ಗೆ WhatsApp ಸಂದೇಶಗಳು (ಐಚ್ಛಿಕ)",
               "bn": "আপনার শিফট, ছুটি আর বেতন নিয়ে WhatsApp মেসেজ (ঐচ্ছিক)",
               "ml": "നിങ്ങളുടെ ഷിഫ്റ്റ്, ലീവ്, ശമ്പളം എന്നിവയെക്കുറിച്ചുള്ള WhatsApp മെസേജുകൾ (നിർബന്ധമില്ല)",
               "ur": "آپ کی شفٹوں، چھٹیوں اور تنخواہ کے بارے میں WhatsApp پیغامات (اختیاری)"}},
    {"key": "directory_phone", "required": False, "withdrawable": True,
     "label": {"en": "Show my phone number to colleagues in the directory (optional)",
               "hi": "डायरेक्टरी में सहकर्मियों को मेरा फ़ोन नंबर दिखाएँ (वैकल्पिक)",
               "ar": "إظهار رقم هاتفي للزملاء في الدليل (اختياري)",
               "mr": "डिरेक्टरीमध्ये सहकाऱ्यांना माझा फोन नंबर दाखवा (ऐच्छिक)",
               "ta": "அடைவில் சக ஊழியர்களுக்கு என் போன் எண்ணைக் காட்டு (விருப்பம்)",
               "te": "డైరెక్టరీలో నా ఫోన్ నంబర్‌ను సహోద్యోగులకు చూపించు (ఐచ్ఛికం)",
               "kn": "ಡೈರೆಕ್ಟರಿಯಲ್ಲಿ ಸಹೋದ್ಯೋಗಿಗಳಿಗೆ ನನ್ನ ಫೋನ್ ಸಂಖ್ಯೆ ತೋರಿಸಿ (ಐಚ್ಛಿಕ)",
               "bn": "ডিরেক্টরিতে সহকর্মীদের আমার ফোন নম্বর দেখান (ঐচ্ছিক)",
               "ml": "ഡയറക്ടറിയിൽ സഹപ്രവർത്തകർക്ക് എന്റെ ഫോൺ നമ്പർ കാണിക്കുക (നിർബന്ധമില്ല)",
               "ur": "ڈائریکٹری میں ساتھیوں کو میرا فون نمبر دکھائیں (اختیاری)"}},
]


def draft_template() -> dict:
    return {"title": dict(DRAFT_TITLE), "body": dict(DRAFT_BODY), "purposes": [dict(p) for p in DRAFT_PURPOSES]}


# ─────────────────────────────────────────────────────────────── notices (HR)

def _clean_text(v, field: str, limit: int) -> dict:
    if not isinstance(v, dict):
        raise _err(field, "Give the text in English (Hindi and Arabic optional)")
    out = {k: str(v.get(k) or "").strip()[:limit] for k in CONTENT_LANGS if str(v.get(k) or "").strip()}
    if not out.get("en"):
        raise _err(field, "The English text is needed")
    return out


def _clean_purposes(v) -> list[dict]:
    if not isinstance(v, list) or not v:
        raise _err("purposes", "List at least one purpose")
    out, keys = [], set()
    for i, p in enumerate(v[:20]):
        if not isinstance(p, dict):
            raise _err("purposes", f"Purpose #{i + 1} is not valid")
        key = "".join(ch for ch in str(p.get("key") or "").strip().lower() if ch.isalnum() or ch == "_")[:40]
        if not key or key in keys:
            raise _err("purposes", f"Purpose #{i + 1}: a short unique key, e.g. whatsapp")
        keys.add(key)
        label = p.get("label")
        label = {"en": str(label)} if isinstance(label, str) else label
        out.append({"key": key, "label": _clean_text(label, "purposes", 300), "required": bool(p.get("required")),
                    "withdrawable": bool(p.get("withdrawable", not p.get("required")))})
    return out


def notice_view(n: ConsentNotice, lang: str | None = None, with_counts: dict | None = None) -> dict:
    def pick(d):
        d = d or {}
        return d.get(lang) or d.get("en") if lang else d
    return {"id": n.id, "version": n.version, "status": n.status, "title": pick(n.title), "body": pick(n.body),
            "purposes": [{**p, "label": pick(p.get("label"))} for p in (n.purposes or [])],
            "published_at": _iso(n.published_at), "archived_at": _iso(n.archived_at),
            "created_at": _iso(n.created_at), **({"counts": with_counts} if with_counts is not None else {})}


def current_notice(db: Session) -> ConsentNotice | None:
    return (db.query(ConsentNotice).filter(ConsentNotice.status == "published")
            .order_by(ConsentNotice.version.desc()).first())


def list_notices(db: Session) -> list[ConsentNotice]:
    return db.query(ConsentNotice).order_by(ConsentNotice.version.desc()).all()


def save_notice(db: Session, user: Employee, data: dict, notice: ConsentNotice | None = None) -> ConsentNotice:
    if notice is not None and notice.status != "draft":
        raise HTTPException(409, "A published notice can't be changed: make a new version")
    base = draft_template() if notice is None else {"title": notice.title, "body": notice.body,
                                                    "purposes": notice.purposes}
    title = _clean_text(data.get("title", base["title"]), "title", 200)
    body = _clean_text(data.get("body", base["body"]), "body", 6000)
    purposes = _clean_purposes(data.get("purposes", base["purposes"]))
    if notice is None:
        open_ = db.query(ConsentNotice).filter(ConsentNotice.status == "draft").first()
        if open_ is not None:
            raise HTTPException(409, f"Version {open_.version} is still a draft: edit, publish or delete it first")
        top = db.query(func.max(ConsentNotice.version)).scalar() or 0
        notice = ConsentNotice(version=top + 1, status="draft", created_by=user.id)
        db.add(notice)
    notice.title, notice.body, notice.purposes = title, body, purposes
    db.commit()
    db.refresh(notice)
    log_action(db, "consent_notice_saved", user.id, {"version": notice.version}, resource_type="consent_notice",
               resource_id=notice.id)
    return notice


def publish(db: Session, user: Employee, notice: ConsentNotice) -> ConsentNotice:
    if notice.status == "published":
        return notice
    if notice.status == "archived":
        raise HTTPException(409, "An archived notice can't be published again: make a new version")
    now = datetime.utcnow()
    for old in db.query(ConsentNotice).filter(ConsentNotice.status == "published"):
        old.status, old.archived_at = "archived", now
    notice.status, notice.published_at, notice.published_by = "published", now, user.id
    db.commit()
    db.refresh(notice)
    log_action(db, "consent_notice_published", user.id, {"version": notice.version}, resource_type="consent_notice",
               resource_id=notice.id)
    return notice


def archive(db: Session, user: Employee, notice: ConsentNotice) -> ConsentNotice:
    """Take a notice down: nobody is asked any more (the answers given are kept)."""
    if notice.status != "archived":
        notice.status, notice.archived_at = "archived", datetime.utcnow()
        db.commit()
        db.refresh(notice)
        log_action(db, "consent_notice_archived", user.id, {"version": notice.version},
                   resource_type="consent_notice", resource_id=notice.id)
    return notice


def delete_draft(db: Session, user: Employee, notice: ConsentNotice) -> None:
    if notice.status != "draft":
        raise HTTPException(409, "Only a draft can be deleted; archive a published notice")
    db.delete(notice)
    db.commit()


# ─────────────────────────────────────────────────────────────── my consent

def _record(db: Session, user: Employee, notice: ConsentNotice) -> ConsentRecord | None:
    return (db.query(ConsentRecord).filter(ConsentRecord.employee_id == user.id,
                                           ConsentRecord.notice_id == notice.id).first())


def _last_record(db: Session, user: Employee) -> ConsentRecord | None:
    return (db.query(ConsentRecord).filter(ConsentRecord.employee_id == user.id)
            .order_by(ConsentRecord.accepted_at.desc(), ConsentRecord.id.desc()).first())


def record_view(r: ConsentRecord | None) -> dict | None:
    if r is None:
        return None
    return {"version": r.version, "accepted_at": _iso(r.accepted_at), "purposes": r.purposes or [],
            "withdrawn": r.withdrawn or {}, "language": r.language}


def my_status(db: Session, user: Employee, lang: str | None = None) -> dict:
    lang = lang if lang in LANGS else (user.language if user.language in LANGS else "en")
    n = current_notice(db)
    rec = _record(db, user, n) if n is not None else None
    last = rec or _last_record(db, user)
    # what the person has now, to pre-tick the optional purposes
    current = {"whatsapp": bool(user.whatsapp_opt_in), "directory_phone": bool(user.directory_show_phone)}
    return {"required": n is not None and rec is None, "language": lang,
            "notice": notice_view(n, lang) if n is not None else None,
            "record": record_view(last), "current": current}


def _purpose_keys(n: ConsentNotice) -> tuple[set, set, dict]:
    ps = n.purposes or []
    return ({p["key"] for p in ps if p.get("required")}, {p["key"] for p in ps if not p.get("required")},
            {p["key"]: p for p in ps})


def _apply_choices(db: Session, user: Employee, chosen: set, optional: set) -> None:
    """The optional purposes the app acts on: WhatsApp and the directory phone follow the person's choice."""
    if "whatsapp" in optional:
        want = "whatsapp" in chosen
        if want and not user.whatsapp_opt_in:
            user.whatsapp_opt_in_at = datetime.utcnow()
        user.whatsapp_opt_in = want
    if "directory_phone" in optional:
        user.directory_show_phone = "directory_phone" in chosen


def accept(db: Session, user: Employee, version: int, purposes: list | None, request=None) -> dict:
    n = current_notice(db)
    if n is None:
        raise HTTPException(409, "There is no notice to agree to")
    if version != n.version:
        raise _err("version", f"The notice changed (now version {n.version}): read it again")
    required, optional, _ = _purpose_keys(n)
    picked = {str(p) for p in (purposes or [])}
    unknown = picked - required - optional
    if unknown:
        raise _err("purposes", f"Not a purpose of this notice: {', '.join(sorted(unknown))}")
    chosen = picked & optional
    rec = _record(db, user, n)
    from app.services.audit_service import _client_ip
    if rec is None:
        rec = ConsentRecord(employee_id=user.id, notice_id=n.id, version=n.version)
        db.add(rec)
    rec.language = user.language if user.language in LANGS else "en"
    rec.purposes = sorted(chosen)
    rec.withdrawn = None
    rec.accepted_at = datetime.utcnow()
    rec.ip_address = _client_ip(request)
    _apply_choices(db, user, chosen, optional)
    db.commit()
    log_action(db, "consent_given", user.id, {"version": n.version, "optional": sorted(chosen)}, request=request,
               resource_type="consent", resource_id=user.id)
    return my_status(db, user)


def _hr_for_privacy(db: Session) -> list[int]:
    return [e.id for e in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True)  # noqa: E712
            if hr_role_of(e) in ("full", "assistant")]


def withdraw(db: Session, user: Employee, purpose: str, request=None) -> dict:
    n = current_notice(db)
    rec = _record(db, user, n) if n is not None else _last_record(db, user)
    if rec is None:
        raise HTTPException(409, "You haven't agreed to a notice yet")
    notice = db.get(ConsentNotice, rec.notice_id) or n
    _, optional, by_key = _purpose_keys(notice)
    p = by_key.get(purpose)
    if p is None:
        raise _err("purpose", "Not a purpose of the notice you agreed to")
    if not p.get("withdrawable", not p.get("required")):
        raise _err("purpose", "This is needed while you work here (the law requires it); ask HR if you have a concern")
    if (rec.withdrawn or {}).get(purpose):
        raise _err("purpose", "Already withdrawn")
    now = datetime.utcnow()
    rec.withdrawn = {**(rec.withdrawn or {}), purpose: now.isoformat() + "Z"}
    rec.purposes = [k for k in (rec.purposes or []) if k != purpose]
    rec.withdrawn_at = now
    if purpose == "whatsapp":
        user.whatsapp_opt_in = False
    elif purpose == "directory_phone":
        user.directory_show_phone = False
    elif purpose == "attendance":
        from app.services.notification_service import notify
        for hid in _hr_for_privacy(db):
            if hid != user.id:
                notify(db, hid, title="Offer another way to punch",
                       message=f"{user.name} withdrew consent to attendance by face and location. "
                               "Offer a PIN or kiosk punch instead.",
                       category="approval", link=f"/employees?focus={user.id}", created_by=user.id, commit=False)
    db.commit()
    log_action(db, "consent_withdrawn", user.id, {"version": rec.version, "purpose": purpose}, request=request,
               resource_type="consent", resource_id=user.id)
    return my_status(db, user)


def report(db: Session) -> dict:
    """Who agreed to which version (%), the optional choices and withdrawals; for the notice in force."""
    n = current_notice(db)
    people = db.query(Employee).filter(Employee.is_active == True).order_by(Employee.name).all()  # noqa: E712
    recs: dict[int, ConsentRecord] = {}
    for r in (db.query(ConsentRecord).order_by(ConsentRecord.accepted_at)):
        prev = recs.get(r.employee_id)
        if prev is None or r.version >= prev.version:
            recs[r.employee_id] = r
    rows, accepted, by_version, optional_yes, withdrawn = [], 0, {}, {}, {}
    for e in people:
        r = recs.get(e.id)
        ok = r is not None and n is not None and r.version == n.version
        accepted += ok
        if r is not None:
            by_version[r.version] = by_version.get(r.version, 0) + 1
            for k in r.purposes or []:
                optional_yes[k] = optional_yes.get(k, 0) + 1
            for k in (r.withdrawn or {}):
                withdrawn[k] = withdrawn.get(k, 0) + 1
        rows.append({"employee_id": e.id, "name": e.name, "employee_code": e.employee_code,
                     "department": e.department, "accepted_current": ok,
                     "version": r.version if r else None, "accepted_at": _iso(r.accepted_at) if r else None,
                     "purposes": (r.purposes or []) if r else [], "withdrawn": sorted((r.withdrawn or {})) if r else []})
    total = len(people)
    return {"notice": notice_view(n) if n else None, "total": total, "accepted": accepted,
            "percent": round(100 * accepted / total, 1) if total else 0.0, "by_version": by_version,
            "optional_yes": optional_yes, "withdrawn": withdrawn, "rows": rows}


# ─────────────────────────────────────────────────────────────── my data (a ZIP)

_SKIP_COLUMNS = {"hashed_password", "token_hash", "otp_hash", "secret", "photo_path", "file_path"}


def _row(obj) -> dict:
    out = {}
    for c in obj.__table__.columns:
        if c.name in _SKIP_COLUMNS or c.name.endswith("_stored") or c.name == "stored":
            continue
        v = getattr(obj, c.name, None)
        out[c.name] = v.isoformat() if isinstance(v, (date, datetime)) else v
    return out


def _rows(db: Session, model, *criteria, order=None) -> list[dict]:
    try:
        q = db.query(model).execution_options(skip_scope=True).filter(*criteria)
        if order is not None:
            q = q.order_by(order)
        return [_row(x) for x in q.limit(20000).all()]
    except Exception as e:           # a table this deployment doesn't have: leave it out, never fail the export
        log.warning("my data export: %s skipped: %s", getattr(model, "__tablename__", model), e)
        db.rollback()
        return []


def _recent_exports(db: Session, user: Employee) -> list[datetime]:
    from app.models.audit_log import AuditLog
    since = datetime.utcnow() - timedelta(days=1)
    return [t for (t,) in db.query(AuditLog.timestamp).filter(AuditLog.action == "my_data_exported",
                                                             AuditLog.performed_by == user.id, AuditLog.timestamp >= since)
            .order_by(AuditLog.timestamp)]


def export_limit_left(db: Session, user: Employee) -> int:
    return max(0, EXPORTS_PER_DAY - len(_recent_exports(db, user)))


def next_export_at(db: Session, user: Employee) -> str | None:
    """When the next download opens: 24 hours after the oldest of the last 3 (a rolling day, not midnight)."""
    done = _recent_exports(db, user)
    if len(done) < EXPORTS_PER_DAY:
        return None
    return _iso(done[-EXPORTS_PER_DAY] + timedelta(days=1))


def my_data_sections(db: Session, user: Employee) -> tuple[dict, list[tuple[str, str]]]:
    """({file name: JSON-able data}, [(path in the ZIP, file on disk)]) of everything held about this person."""
    from app.models.attendance import AttendanceLog, AttendancePunch
    from app.models.leave import LeaveBalance, LeaveRequest
    from app.models.payroll import PayrollRecord
    uid = user.id
    data: dict = {}
    files: list[tuple[str, str]] = []
    me = _row(user)
    data["me.json"] = {"employee": me, "consent": [record_view(r) for r in db.query(ConsentRecord)
                                                   .filter(ConsentRecord.employee_id == uid)]}
    try:
        from app.models.compliance import EmployeeStatutory
        data["me.json"]["statutory"] = _rows(db, EmployeeStatutory, EmployeeStatutory.employee_id == uid)
    except ImportError:
        pass
    data["attendance.json"] = {
        "days": _rows(db, AttendanceLog, AttendanceLog.employee_id == uid, order=AttendanceLog.date),
        "punches": _rows(db, AttendancePunch, AttendancePunch.employee_id == uid, order=AttendancePunch.punched_at)
        if hasattr(AttendancePunch, "employee_id") else []}
    data["leave.json"] = {"requests": _rows(db, LeaveRequest, LeaveRequest.employee_id == uid),
                          "balances": _rows(db, LeaveBalance, LeaveBalance.employee_id == uid)}
    data["payroll.json"] = {"payslips": _rows(db, PayrollRecord, PayrollRecord.employee_id == uid,
                                              PayrollRecord.status == "final")}
    extra: dict = {}

    def add(key: str, module: str, cls: str, col: str = "employee_id"):
        try:
            mod = __import__(module, fromlist=[cls])
            model = getattr(mod, cls)
            extra[key] = _rows(db, model, getattr(model, col) == uid)
        except (ImportError, AttributeError):
            pass
    add("tax_declarations", "app.models.tax", "TaxDeclaration")
    add("loans", "app.models.compliance", "EmployeeLoan")
    from app.models.compliance import FinalSettlement           # 69: not the F&F of an exit still confidential
    from app.models.exit import ExitCase as _Exit
    held = [i for (i,) in db.query(_Exit.settlement_id).execution_options(skip_scope=True).filter(
        _Exit.employee_id == uid, _Exit.confidential == True, _Exit.released_at.is_(None),  # noqa: E712
        _Exit.settlement_id.isnot(None))]
    extra["final_settlements"] = _rows(db, FinalSettlement, FinalSettlement.employee_id == uid,
                                       FinalSettlement.id.notin_(held or [0]))
    add("expense_claims", "app.models.expense", "ExpenseClaim")
    add("travel_requests", "app.models.expense", "TravelRequest")
    add("profile_change_requests", "app.models.profile_change", "ProfileChangeRequest")
    add("help_tickets", "app.models.helpdesk", "HelpTicket")
    add("goals", "app.models.goal", "Goal")
    add("job_changes", "app.models.job", "JobChange")
    add("employment_history", "app.models.workforce", "EmploymentEvent")       # §74 (succession data: never)
    from app.models.exit import ExitCase                     # 69: a confidential exit once it is released
    from sqlalchemy import or_
    extra["exit_cases"] = _rows(db, ExitCase, ExitCase.employee_id == uid,
                                or_(ExitCase.confidential == False, ExitCase.released_at.isnot(None)))  # noqa: E712
    add("attendance_corrections", "app.models.timesheet", "AttendanceCorrection")
    add("notifications", "app.models.notification", "Notification")
    add("field_visits", "app.models.field", "FieldVisit")            # 34 I1
    add("location_points", "app.models.field", "LocationPoint")
    add("disclosure_answers", "app.models.disclosure", "DisclosureAnswer")      # §80 D7: their own answers
    from app.services import discipline                     # 43 B: as the person sees them, once told
    extra["discipline_cases"] = discipline.told(db, user)
    data["requests.json"] = extra
    perf: dict = {}                               # about them: reviews, calibration, PIPs (not peers' identities)
    for key, cls in (("review_forms", "ReviewForm"), ("calibration_changes", "CalibrationChange"), ("pips", "Pip")):
        try:
            mod = __import__("app.models.performance", fromlist=[cls])
            model = getattr(mod, cls)
            perf[key] = _rows(db, model, model.employee_id == uid)
        except (ImportError, AttributeError):
            pass
    from app.models.performance import ReviewForm, ReviewFormVersion     # §78 V: their own self review's versions
    mine = [r.id for r in db.query(ReviewForm.id).execution_options(skip_scope=True).filter(ReviewForm.employee_id == uid)]
    perf["self_review_versions"] = _rows(db, ReviewFormVersion, ReviewFormVersion.form_id.in_(mine or [0]),
                                         ReviewFormVersion.part == "self")
    data["performance.json"] = perf

    # documents and my own files
    docs: dict = {}
    from app.models.document import Document
    letters = (db.query(Document).execution_options(skip_scope=True)
               .filter(Document.employee_id == uid, Document.status == "published").all())
    docs["letters"] = [_row(d) for d in letters]
    for d in letters:
        if d.file_path and os.path.isfile(d.file_path):
            files.append((f"files/letters/{d.id}_{os.path.basename(d.filename or d.file_path)}", d.file_path))
    from app.models.org import EmployeeIdDocument
    from app.services import vault
    ids = (db.query(EmployeeIdDocument).execution_options(skip_scope=True)
           .filter(EmployeeIdDocument.employee_id == uid).all())
    docs["id_documents"] = [_row(d) for d in ids]
    for d in ids:
        if d.file_stored:
            p = os.path.join(vault.FILES_DIR, os.path.basename(d.file_stored))
            if os.path.isfile(p):
                files.append((f"files/vault/{d.id}_{os.path.basename(d.file_name or d.file_stored)}", p))
    from app.services import profile_photo
    me = db.get(Employee, uid)
    if me is not None and profile_photo.path(me) and os.path.isfile(profile_photo.path(me)):
        files.append(("files/profile/photo.jpg", profile_photo.path(me)))
    try:
        from app.models.profile_change import ProfileChangeRequest
        from app.services import profile_changes
        for r in db.query(ProfileChangeRequest).filter(ProfileChangeRequest.employee_id == uid,
                                                       ProfileChangeRequest.proof_stored.isnot(None)):
            p = profile_changes.proof_path(r)
            if os.path.isfile(p):
                files.append((f"files/profile/{r.id}_{os.path.basename(r.proof_name or r.proof_stored)}", p))
    except ImportError:
        pass
    try:
        from app.models.expense import ExpenseClaim, ExpenseLine
        from app.services import expenses
        lines = (db.query(ExpenseLine).join(ExpenseClaim, ExpenseClaim.id == ExpenseLine.claim_id)
                 .filter(ExpenseClaim.employee_id == uid, ExpenseLine.receipt_stored.isnot(None)).all())
        for ln in lines:
            p = os.path.join(expenses.FILES_DIR, os.path.basename(ln.receipt_stored))
            if os.path.isfile(p):
                files.append((f"files/receipts/{ln.id}_{os.path.basename(ln.receipt_name or ln.receipt_stored)}", p))
    except ImportError:
        pass
    try:
        from app.routers.employees import EMPLOYEE_DOCS_DIR
        folder = os.path.join(EMPLOYEE_DOCS_DIR, str(uid))
        if os.path.isdir(folder):
            for fn in sorted(os.listdir(folder)):
                if os.path.isfile(os.path.join(folder, fn)):
                    files.append((f"files/uploads/{fn}", os.path.join(folder, fn)))
    except ImportError:
        pass
    try:                                              # 51: saved chats with the AI Assistant and their files
        from app.models.ai_chat import AiAttachment, AiConversation, AiMessage
        from app.services import ai_files, filestore
        chats = _rows(db, AiConversation, AiConversation.employee_id == uid, order=AiConversation.created_at)
        ids = [c["id"] for c in chats]
        data["ai_chats.json"] = {
            "chats": chats,
            "messages": _rows(db, AiMessage, AiMessage.conversation_id.in_(ids), order=AiMessage.id) if ids else [],
            "files": _rows(db, AiAttachment, AiAttachment.employee_id == uid, order=AiAttachment.created_at)}
        for a in db.query(AiAttachment).filter(AiAttachment.employee_id == uid):
            p = ai_files.path(a.stored)
            if os.path.isfile(p) and not filestore.is_held(p):
                files.append((f"files/ai_chat/{a.id[:8]}_{os.path.basename(a.name)}", p))
    except ImportError:
        pass
    docs["files_included"] = [z for z, _ in files]
    data["documents.json"] = docs
    return data, files


README = ("Everything this HR system holds about you, as of {when} (UTC).\n\n"
          "me.json          your employee record, statutory details and consent answers\n"
          "attendance.json  your attendance days and punches\n"
          "leave.json       your leave requests and balances\n"
          "payroll.json     your final payslips\n"
          "requests.json    tax declarations, loans, expenses, profile changes, helpdesk tickets, goals, ...\n"
          "documents.json   your letters and ID documents; files/ holds the files themselves\n"
          "ai_chats.json    your saved chats with the AI Assistant; files/ai_chat/ the files you attached\n\n"
          "Something wrong? Ask for a correction from My profile -> Ask to change.\n")


def build_export(db: Session, user: Employee) -> tuple[tempfile.SpooledTemporaryFile, int, list]:
    """The ZIP in a spooled temporary file (kept in memory up to 8 MB, then on disk), its size, the parts."""
    data, files = my_data_sections(db, user)
    out = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", README.format(when=datetime.utcnow().strftime("%Y-%m-%d %H:%M")))
        for name, body in data.items():
            z.writestr(name, json.dumps(body, indent=2, default=str, ensure_ascii=False))
        for arc, path in files:
            try:
                from app.services import filestore              # 28 O: decrypted into the export
                z.writestr(arc, filestore.read(path))
            except (OSError, Exception):  # noqa: BLE001
                pass
    size = out.tell()
    out.seek(0)
    return out, size, sorted(data) + [a for a, _ in files]


def iter_file(f, chunk: int = 64 * 1024):
    try:
        while True:
            b = f.read(chunk)
            if not b:
                break
            yield b
    finally:
        f.close()


# ─────────────────────────────────────────────────────────────── legal holds

def hold_view(h: LegalHold, names: dict | None = None) -> dict:
    names = names or {}
    return {"id": h.id, "employee_id": h.employee_id, "name": names.get(h.employee_id), "reason": h.reason,
            "active": h.active, "placed_at": _iso(h.placed_at), "placed_by": h.placed_by,
            "released_at": _iso(h.released_at)}


def held_ids(db: Session) -> set[int]:
    return {r[0] for r in db.query(LegalHold.employee_id).filter(LegalHold.active == True)}  # noqa: E712


def holds(db: Session) -> list[dict]:
    rows = db.query(LegalHold).order_by(LegalHold.active.desc(), LegalHold.placed_at.desc()).limit(1000).all()
    names = dict(db.query(Employee.id, Employee.name).execution_options(skip_scope=True)
                 .filter(Employee.id.in_([r.employee_id for r in rows] or [-1])).all())
    return [hold_view(h, names) for h in rows]


def place_hold(db: Session, user: Employee, employee_id: int, reason: str) -> LegalHold:
    emp = db.get(Employee, employee_id)
    if emp is None:
        raise _err("employee_id", "Choose the person")
    reason = (reason or "").strip()[:300]
    if len(reason) < 3:
        raise _err("reason", "Why the hold (a dispute, an inspection, a court order...)")
    if employee_id in held_ids(db):
        raise _err("employee_id", f"{emp.name} is already on hold")
    h = LegalHold(employee_id=employee_id, reason=reason, placed_by=user.id)
    db.add(h)
    db.commit()
    db.refresh(h)
    log_action(db, "legal_hold_placed", user.id, {"employee_id": employee_id}, resource_type="employee",
               resource_id=employee_id)
    return h


def release_hold(db: Session, user: Employee, h: LegalHold) -> LegalHold:
    if h.active:
        h.active, h.released_at, h.released_by = False, datetime.utcnow(), user.id
        db.commit()
        db.refresh(h)
        log_action(db, "legal_hold_released", user.id, {"employee_id": h.employee_id}, resource_type="employee",
                   resource_id=h.employee_id)
    return h


# ─────────────────────────────────────────────────────────────── breach log

SEVERITIES = ("low", "medium", "high")


REGULATORS = {"IN": "Data Protection Board of India", "JM": "Information Commissioner (Jamaica)"}
REPORT_HOURS = 72.0                                        # DPDP Rules 2025 (India) and Jamaica's DPA 2020


def breach_regulator(db: Session | None, b: DataBreach) -> tuple[str, float]:
    """§79: who the breach is reported to and within how many hours: the countries of the people affected (or of
    the active companies when no one is named); each country's regulator, the shortest time."""
    if db is None:
        return REGULATORS["IN"], REPORT_HOURS
    from app.models.org import LegalEntity
    from app.services import india_compliance, org_scope
    ents = []
    if b.people_ids:
        for e in db.query(Employee).execution_options(skip_scope=True).filter(Employee.id.in_(b.people_ids)).all():
            ent = org_scope.entity_of(db, e)
            if ent is not None and ent not in ents:
                ents.append(ent)
    if not ents:
        ents = db.query(LegalEntity).execution_options(skip_scope=True).filter(LegalEntity.is_active == True).all()  # noqa: E712
    names, hours = [], []
    for ent in ents:
        name = REGULATORS.get(ent.country, "The country's data protection regulator")
        if name not in names:
            names.append(name)
        hours.append(float(india_compliance.rules_of(ent).get("data_breach_hours") or REPORT_HOURS))
    return (" / ".join(names) or REGULATORS["IN"]), (min(hours) if hours else REPORT_HOURS)


def breach_view(b: DataBreach, db: Session | None = None) -> dict:
    regulator, hours = breach_regulator(db, b)
    due = b.found_at + timedelta(hours=hours) if b.found_at else None
    return {"id": b.id, "found_at": _iso(b.found_at), "title": b.title, "description": b.description,
            "regulator": regulator, "report_due_at": _iso(due),
            "report_overdue": bool(due and b.reported_to_board_at is None and datetime.utcnow() > due),
            "data_affected": b.data_affected or [], "people_count": b.people_count, "people_ids": b.people_ids or [],
            "severity": b.severity, "kind": b.kind or "privacy", "reported_to_board_at": _iso(b.reported_to_board_at),
            "people_told_at": _iso(b.people_told_at), "actions": b.actions, "status": b.status,
            "created_by": b.created_by, "created_at": _iso(b.created_at), "updated_at": _iso(b.updated_at)}


def _dt(v, field: str) -> datetime | None:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.replace(tzinfo=None)
    if isinstance(v, date):
        return datetime.combine(v, datetime.min.time())
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        raise _err(field, "A date and time, e.g. 2026-11-16T10:30")


def save_breach(db: Session, user: Employee, data: dict, b: DataBreach | None = None) -> DataBreach:
    creating = b is None
    b = b or DataBreach(created_by=user.id)
    if creating or "found_at" in data:
        found = _dt(data.get("found_at"), "found_at")
        if found is None:
            raise _err("found_at", "When it was found")
        if found > datetime.utcnow() + timedelta(days=1):
            raise _err("found_at", "Not in the future")
        b.found_at = found
    if data.get("kind") is not None:
        if data["kind"] not in ("privacy", "security", "both"):
            raise _err("kind", "privacy, security or both")
        b.kind = data["kind"]
    if creating or "title" in data:
        t = str(data.get("title") or "").strip()[:200]
        if len(t) < 3:
            raise _err("title", "A short title, e.g. Laptop with payslips lost")
        b.title = t
    if creating or "description" in data:
        d = str(data.get("description") or "").strip()[:5000]
        if len(d) < 10:
            raise _err("description", "What happened (at least a sentence)")
        b.description = d
    if "data_affected" in data:
        v = data.get("data_affected") or []
        if not isinstance(v, list):
            raise _err("data_affected", "A list, e.g. [\"phone\", \"bank_account\"]")
        b.data_affected = [str(x).strip()[:60] for x in v if str(x).strip()][:40]
    if "people_ids" in data:
        v = data.get("people_ids") or []
        if not isinstance(v, list) or not all(isinstance(x, int) for x in v):
            raise _err("people_ids", "Employee ids")
        b.people_ids = sorted(set(v))[:100000] or None
    if "people_count" in data or "people_ids" in data:
        n = data.get("people_count")
        n = len(b.people_ids or []) if n in (None, "") else n
        try:
            n = int(n)
        except (TypeError, ValueError):
            raise _err("people_count", "A number")
        if n < 0:
            raise _err("people_count", "Not negative")
        if n > 100_000_000:
            raise _err("people_count", "At most 100,000,000")
        b.people_count = max(n, len(b.people_ids or []))
    if "severity" in data:
        if data["severity"] not in SEVERITIES:
            raise _err("severity", "low, medium or high")
        b.severity = data["severity"]
    for k in ("reported_to_board_at", "people_told_at"):
        if k in data:
            v = _dt(data.get(k), k)
            if v is not None and b.found_at and v < b.found_at - timedelta(days=1):
                raise _err(k, "Not before it was found")
            setattr(b, k, v)
    if "actions" in data:
        b.actions = (str(data.get("actions") or "").strip()[:5000]) or None
    if "status" in data:
        if data["status"] not in ("open", "closed"):
            raise _err("status", "open or closed")
        b.status = data["status"]
    if creating:
        b.data_affected = b.data_affected or []
        b.people_count = b.people_count or 0
        db.add(b)
    db.commit()
    db.refresh(b)
    log_action(db, "data_breach_recorded" if creating else "data_breach_updated", user.id,
               {"breach_id": b.id, "people_count": b.people_count, "fields": sorted(data)},
               resource_type="data_breach", resource_id=b.id)
    return b
