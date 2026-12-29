"""
Roadmap 29 D: the public careers page (per company, en / hi / ar), applying with a phone code, the candidate's link.

  entity_or_404(db, id)            an active company
  open_vacancies(db, entity, q)    open, public, in date; filtered by words (title, site, shift)
  job_view(db, v, lang, full)      public fields only + pay_text (+ questions, JSON-LD JobPosting when full)
  sitemap_xml(db, entity)          the careers page and its jobs
  send_otp / verify_otp            a 6-digit code to the phone: 10 min, 60 s gap, 5 an hour, locked after 5 wrong
  apply_form(...)                  the careers page's form: code checked, consent, applicant reused, screened
  screen(db, app)                  evaluate and move: shortlisted / HR review / knock-out end
  store_resume(db, a, ...)         the file encrypted under recruit_core.FILES_DIR; parsed by 29 C when present
  link_view / link_keep / link_erase   the candidate's link (status, keep me in the pool, delete my data)
  pick_lang / header_lang          the candidate's language: given (query / form), else Accept-Language, else en
  logo_file / logo_bytes           the company's logo image, if one is stored under BRANDING_DIR
"""
from __future__ import annotations

import hmac
import json
import logging
import os
import re
import secrets
import uuid
from datetime import date, datetime, timedelta
from xml.sax.saxutils import escape

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.langs import DIGITS, LANGS, WORD, WORDS
from app.models.location import Location
from app.models.org import LegalEntity
from app.models.recruit import CHANNELS, ApplicantFile, Application, Interview, MeeraSession, Vacancy
from app.services import recruit_core as rc
from app.services import recruit_texts
from app.services.recruit_texts import t
from app.schemas.employee import FORMULA_START

log = logging.getLogger(__name__)

OTP_TTL = timedelta(minutes=10)
OTP_GAP = 60
OTP_PER_HOUR = 5
MAX_FAILS = 5
LOCK = timedelta(minutes=15)
RESUME_MAX = 10 * 1024 * 1024
LOGO_MAX = 2 * 1024 * 1024
BRANDING_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "branding")
LOGO_TYPES = {".png": ("image/png", b"\x89PNG"), ".jpg": ("image/jpeg", b"\xff\xd8"),
              ".jpeg": ("image/jpeg", b"\xff\xd8"), ".webp": ("image/webp", b"RIFF")}
RESUME_TYPES = {".pdf": "application/pdf", ".doc": "application/msword", ".webp": "image/webp",
                ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
EMPLOYMENT = {"full_time": "FULL_TIME", "part_time": "PART_TIME", "contract": "CONTRACTOR",
              "temporary": "TEMPORARY", "seasonal": "TEMPORARY", "intern": "INTERN", "apprentice": "INTERN"}
UNIT = {"monthly": "MONTH", "daily": "DAY", "ctc_year": "YEAR"}

recruit_texts.add({
    "en": {
        "e_page": "This careers page does not exist", "e_job_closed": "This job is not open any more",
        "e_name": "Your full name, please", "e_consent": "Please agree to the notice to apply",
        "e_email": "An e-mail address like name@example.com", "e_answer": "Please answer this question",
        "e_answers": "The answers could not be read. Please try again.",
        "e_phone": "A mobile number, please (with the country code if it is not from here)",
        "e_resume_type": "A PDF, Word file or a photo (JPG / PNG), please",
        "e_resume_size": "The file must be up to {mb} MB", "e_resume_bad": "This file doesn't look like a {ext} file",
        "e_otp_first": "Ask for a code first.", "e_otp_expired": "This code has expired. Ask for a new one.",
        "e_otp_wrong": "That code is not right. {left} tries left.",
        "e_otp_wrong_format": "The 6-digit code from the message, please.",
        "e_otp_locked": "Too many wrong codes. Please wait 15 minutes, then ask for a new code.",
        "e_otp_wait": "A code was just sent. You can ask for a new one in {n} seconds.",
        "e_otp_hour": "Too many codes asked for in an hour. Please try again later.",
        "e_otp_send": "We could not send the code just now. Please try again in a minute.",
        "e_link_bad": "This link is not valid. Check that you opened the whole link from the message.",
        "e_link_expired": "This link has expired. Ask us for a new one on WhatsApp or on the careers page.",
        "e_erased": "These details have been deleted.",
        "e_chat_ended": "This chat has ended. Please start again.",
        "e_chat_apply": "Please apply for a job first; Meera will ask for your resume.",
        "e_too_many": "Too many messages. Please try again later.",
        "e_token_bad": "This token is not valid", "e_no_interview": "You have no interview booked",
        "status_link": "You can see your application for {job} ({code}) and its next steps here: {link}",
        "applied_known": "We have your application for {job} ({code}). We will send the next steps to your phone.",
        "e_name_formula": "A name can't start with = + - or @",
    },
    "hi": {
        "e_page": "यह करियर पेज मौजूद नहीं है", "e_job_closed": "यह नौकरी अब खुली नहीं है",
        "e_name": "कृपया अपना पूरा नाम लिखें", "e_consent": "आवेदन के लिए कृपया सूचना से सहमति दें",
        "e_email": "name@example.com जैसा ई-मेल पता लिखें", "e_answer": "कृपया इस सवाल का जवाब दें",
        "e_answers": "जवाब पढ़े नहीं जा सके। कृपया फिर से कोशिश करें।",
        "e_phone": "कृपया मोबाइल नंबर लिखें (दूसरे देश का हो तो देश कोड के साथ)",
        "e_resume_type": "कृपया PDF, Word फ़ाइल या फ़ोटो (JPG / PNG) दें",
        "e_resume_size": "फ़ाइल {mb} MB तक की होनी चाहिए", "e_resume_bad": "यह फ़ाइल {ext} फ़ाइल नहीं लगती",
        "e_otp_first": "पहले कोड माँगें।", "e_otp_expired": "यह कोड पुराना हो गया। नया कोड माँगें।",
        "e_otp_wrong": "यह कोड सही नहीं है। {left} कोशिशें बाकी हैं।",
        "e_otp_wrong_format": "कृपया संदेश में आया 6 अंकों का कोड लिखें।",
        "e_otp_locked": "बहुत बार गलत कोड। 15 मिनट रुककर नया कोड माँगें।",
        "e_otp_wait": "कोड अभी भेजा गया है। नया कोड {n} सेकंड बाद माँग सकते हैं।",
        "e_otp_hour": "एक घंटे में बहुत सारे कोड माँगे गए। कृपया बाद में कोशिश करें।",
        "e_otp_send": "अभी कोड नहीं भेज पाए। एक मिनट बाद फिर कोशिश करें।",
        "e_link_bad": "यह लिंक सही नहीं है। देखें कि आपने संदेश का पूरा लिंक खोला है।",
        "e_link_expired": "इस लिंक का समय खत्म हो गया। WhatsApp या करियर पेज पर नया लिंक माँगें।",
        "e_erased": "यह जानकारी मिटा दी गई है।",
        "e_chat_ended": "यह चैट खत्म हो गई। कृपया फिर से शुरू करें।",
        "e_chat_apply": "पहले किसी नौकरी के लिए आवेदन करें; मीरा आपका बायोडाटा माँगेगी।",
        "e_too_many": "बहुत सारे संदेश। कृपया थोड़ी देर बाद कोशिश करें।",
        "e_token_bad": "यह टोकन सही नहीं है", "e_no_interview": "आपका कोई इंटरव्यू तय नहीं है",
        "status_link": "{job} ({code}) के लिए अपना आवेदन और अगले कदम यहाँ देखें: {link}",
    },
    "ar": {
        "e_page": "صفحة الوظائف هذه غير موجودة", "e_job_closed": "هذه الوظيفة لم تعد متاحة",
        "e_name": "اسمك الكامل من فضلك", "e_consent": "يرجى الموافقة على الإشعار للتقديم",
        "e_email": "بريد إلكتروني مثل name@example.com", "e_answer": "يرجى الإجابة عن هذا السؤال",
        "e_answers": "تعذّرت قراءة الإجابات. حاول مرة أخرى.",
        "e_phone": "رقم جوال من فضلك (مع رمز الدولة إن لم يكن من هنا)",
        "e_resume_type": "ملف PDF أو Word أو صورة (JPG / PNG) من فضلك",
        "e_resume_size": "يجب ألا يزيد الملف عن {mb} ميغابايت", "e_resume_bad": "لا يبدو هذا الملف ملف {ext}",
        "e_otp_first": "اطلب رمزاً أولاً.", "e_otp_expired": "انتهت صلاحية هذا الرمز. اطلب رمزاً جديداً.",
        "e_otp_wrong": "الرمز غير صحيح. المحاولات المتبقية: {left}.",
        "e_otp_wrong_format": "اكتب الرمز المكوّن من 6 أرقام من الرسالة من فضلك.",
        "e_otp_locked": "رموز خاطئة كثيرة. انتظر 15 دقيقة ثم اطلب رمزاً جديداً.",
        "e_otp_wait": "تم إرسال رمز للتو. يمكنك طلب رمز جديد بعد {n} ثانية.",
        "e_otp_hour": "طلبت رموزاً كثيرة خلال ساعة. حاول لاحقاً من فضلك.",
        "e_otp_send": "لم نستطع إرسال الرمز الآن. حاول بعد دقيقة.",
        "e_link_bad": "هذا الرابط غير صالح. تأكد أنك فتحت الرابط كاملاً من الرسالة.",
        "e_link_expired": "انتهت صلاحية هذا الرابط. اطلب رابطاً جديداً عبر واتساب أو صفحة الوظائف.",
        "e_erased": "تم حذف هذه البيانات.",
        "e_chat_ended": "انتهت هذه المحادثة. ابدأ من جديد من فضلك.",
        "e_chat_apply": "قدّم على وظيفة أولاً؛ ستطلب منك ميرا سيرتك الذاتية.",
        "e_too_many": "رسائل كثيرة. حاول لاحقاً من فضلك.",
        "e_token_bad": "هذا الرمز غير صالح", "e_no_interview": "ليس لديك مقابلة محجوزة",
        "status_link": "يمكنك متابعة طلبك لوظيفة {job} ({code}) وخطواته التالية هنا: {link}",
    },
    "mr": {
        "e_page": "हे करिअर पेज अस्तित्वात नाही",
        "e_job_closed": "ही नोकरी आता उपलब्ध नाही",
        "e_name": "कृपया तुमचे पूर्ण नाव लिहा",
        "e_consent": "अर्ज करण्यासाठी कृपया सूचनेला संमती द्या",
        "e_email": "name@example.com सारखा ई-मेल पत्ता लिहा",
        "e_answer": "कृपया या प्रश्नाचे उत्तर द्या",
        "e_answers": "उत्तरे वाचता आली नाहीत. कृपया पुन्हा प्रयत्न करा.",
        "e_phone": "कृपया मोबाइल नंबर लिहा (इथला नसेल तर देशाच्या कोडसह)",
        "e_resume_type": "कृपया PDF, Word फाइल किंवा फोटो (JPG / PNG) द्या",
        "e_resume_size": "फाइल {mb} MB पर्यंतच असावी",
        "e_resume_bad": "ही फाइल {ext} फाइल वाटत नाही",
        "e_otp_first": "आधी कोड मागा.",
        "e_otp_expired": "या कोडची मुदत संपली आहे. नवीन कोड मागा.",
        "e_otp_wrong": "हा कोड बरोबर नाही. {left} प्रयत्न उरले.",
        "e_otp_wrong_format": "कृपया मेसेजमध्ये आलेला 6 अंकी कोड लिहा.",
        "e_otp_locked": "खूप वेळा चुकीचा कोड टाकला. कृपया 15 मिनिटे थांबा, मग नवीन कोड मागा.",
        "e_otp_wait": "आत्ताच कोड पाठवला आहे. {n} सेकंदांनी नवीन कोड मागू शकता.",
        "e_otp_hour": "एका तासात खूप कोड मागितले. कृपया नंतर पुन्हा प्रयत्न करा.",
        "e_otp_send": "आत्ता कोड पाठवता आला नाही. कृपया एका मिनिटाने पुन्हा प्रयत्न करा.",
        "e_link_bad": "ही लिंक चुकीची आहे. मेसेजमधील पूर्ण लिंक उघडली आहे का ते तपासा.",
        "e_link_expired": "या लिंकची मुदत संपली आहे. WhatsApp वर किंवा करिअर पेजवर आमच्याकडे नवीन लिंक मागा.",
        "e_erased": "ही माहिती पुसली गेली आहे.",
        "e_chat_ended": "ही चॅट संपली आहे. कृपया पुन्हा सुरू करा.",
        "e_chat_apply": "कृपया आधी नोकरीसाठी अर्ज करा; मग मीरा तुमचा बायोडेटा मागेल.",
        "e_too_many": "खूप जास्त मेसेज. कृपया नंतर पुन्हा प्रयत्न करा.",
        "e_token_bad": "हे टोकन चुकीचे आहे",
        "e_no_interview": "तुमची कोणतीही मुलाखत बुक केलेली नाही",
        "status_link": "{job} ({code}) साठीचा तुमचा अर्ज आणि त्याचे पुढचे टप्पे तुम्ही इथे पाहू शकता: {link}",
    },
    "ta": {
        "e_page": "இந்த வேலைவாய்ப்புப் பக்கம் இல்லை",
        "e_job_closed": "இந்த வேலை இனி திறந்திருக்கவில்லை",
        "e_name": "உங்கள் முழுப் பெயரை உள்ளிடவும்",
        "e_consent": "விண்ணப்பிக்க அறிவிப்புக்கு ஒப்புக்கொள்ளவும்",
        "e_email": "name@example.com போன்ற மின்னஞ்சல் முகவரி",
        "e_answer": "இந்தக் கேள்விக்குப் பதில் அளிக்கவும்",
        "e_answers": "பதில்களைப் படிக்க முடியவில்லை. மீண்டும் முயலவும்.",
        "e_phone": "மொபைல் எண்ணை உள்ளிடவும் (இந்த நாட்டு எண் இல்லையென்றால் நாட்டுக் குறியீட்டுடன்)",
        "e_resume_type": "PDF, Word கோப்பு அல்லது புகைப்படம் (JPG / PNG) மட்டும்",
        "e_resume_size": "கோப்பு {mb} MB-க்குள் இருக்க வேண்டும்",
        "e_resume_bad": "இந்தக் கோப்பு {ext} கோப்பு போலத் தெரியவில்லை",
        "e_otp_first": "முதலில் ஒரு கோடு கேளுங்கள்.",
        "e_otp_expired": "இந்தக் கோடு காலாவதியானது. புதியதைக் கேளுங்கள்.",
        "e_otp_wrong": "அந்தக் கோடு சரியில்லை. இன்னும் {left} முயற்சிகள் உள்ளன.",
        "e_otp_wrong_format": "செய்தியில் வந்த 6 இலக்க கோடை உள்ளிடவும்.",
        "e_otp_locked": "அதிகமான தவறான கோடுகள். 15 நிமிடங்கள் காத்திருந்து, பின் புதிய கோடு கேளுங்கள்.",
        "e_otp_wait": "இப்போதுதான் கோடு அனுப்பப்பட்டது. {n} வினாடிகளில் புதியதைக் கேட்கலாம்.",
        "e_otp_hour": "ஒரு மணி நேரத்தில் அதிகமான கோடுகள் கேட்கப்பட்டன. பிறகு மீண்டும் முயலவும்.",
        "e_otp_send": "இப்போது கோடை அனுப்ப முடியவில்லை. ஒரு நிமிடத்தில் மீண்டும் முயலவும்.",
        "e_link_bad": "இந்த லிங்க் சரியானதல்ல. செய்தியில் உள்ள முழு லிங்க்கையும் திறந்தீர்களா எனப் பாருங்கள்.",
        "e_link_expired": ("இந்த லிங்க் காலாவதியாகிவிட்டது. WhatsApp-இல் அல்லது வேலைவாய்ப்புப் பக்கத்தில் புதிய "
                           "லிங்க் கேளுங்கள்."),
        "e_erased": "இந்த விவரங்கள் நீக்கப்பட்டன.",
        "e_chat_ended": "இந்த அரட்டை முடிந்தது. மீண்டும் தொடங்கவும்.",
        "e_chat_apply": "முதலில் ஒரு வேலைக்கு விண்ணப்பிக்கவும்; மீரா உங்கள் ரெஸ்யூமைக் கேட்பார்.",
        "e_too_many": "அதிகமான செய்திகள். பிறகு மீண்டும் முயலவும்.",
        "e_token_bad": "இந்த டோக்கன் சரியானதல்ல",
        "e_no_interview": "உங்களுக்கு நேர்காணல் எதுவும் புக் செய்யப்படவில்லை",
        "status_link": "{job} ({code}) வேலைக்கான உங்கள் விண்ணப்பத்தையும் அடுத்த படிகளையும் இங்கே பார்க்கலாம்: {link}",
    },
    "te": {
        "e_page": "ఈ కెరీర్స్ పేజీ లేదు",
        "e_job_closed": "ఈ ఉద్యోగం ఇక తెరిచి లేదు",
        "e_name": "దయచేసి మీ పూర్తి పేరు ఇవ్వండి",
        "e_consent": "దరఖాస్తు చేయడానికి దయచేసి నోటీసుకు అంగీకరించండి",
        "e_email": "name@example.com లాంటి ఈమెయిల్ చిరునామా ఇవ్వండి",
        "e_answer": "దయచేసి ఈ ప్రశ్నకు జవాబు ఇవ్వండి",
        "e_answers": "జవాబులు చదవలేకపోయాం. దయచేసి మళ్లీ ప్రయత్నించండి.",
        "e_phone": "దయచేసి మొబైల్ నంబర్ ఇవ్వండి (ఇక్కడిది కాకపోతే కంట్రీ కోడ్‌తో)",
        "e_resume_type": "దయచేసి PDF, Word ఫైల్ లేదా ఫోటో (JPG / PNG) ఇవ్వండి",
        "e_resume_size": "ఫైల్ {mb} MB లోపు ఉండాలి",
        "e_resume_bad": "ఈ ఫైల్ {ext} ఫైల్‌లా కనిపించడం లేదు",
        "e_otp_first": "ముందు కోడ్ అడగండి.",
        "e_otp_expired": "ఈ కోడ్ గడువు ముగిసింది. కొత్తది అడగండి.",
        "e_otp_wrong": "ఆ కోడ్ సరైనది కాదు. ఇంకా {left} ప్రయత్నాలు మిగిలాయి.",
        "e_otp_wrong_format": "దయచేసి సందేశంలో వచ్చిన 6 అంకెల కోడ్ ఇవ్వండి.",
        "e_otp_locked": "చాలా తప్పు కోడ్‌లు. దయచేసి 15 నిమిషాలు ఆగి, తర్వాత కొత్త కోడ్ అడగండి.",
        "e_otp_wait": "ఇప్పుడే కోడ్ పంపాం. {n} సెకన్ల తర్వాత కొత్తది అడగవచ్చు.",
        "e_otp_hour": "ఒక గంటలో చాలా కోడ్‌లు అడిగారు. దయచేసి తర్వాత మళ్లీ ప్రయత్నించండి.",
        "e_otp_send": "ఇప్పుడు కోడ్ పంపలేకపోయాం. దయచేసి ఒక నిమిషం తర్వాత మళ్లీ ప్రయత్నించండి.",
        "e_link_bad": "ఈ లింక్ చెల్లదు. సందేశంలోని పూర్తి లింక్ తెరిచారో లేదో చూడండి.",
        "e_link_expired": "ఈ లింక్ గడువు ముగిసింది. WhatsApp లో లేదా కెరీర్స్ పేజీలో కొత్తది అడగండి.",
        "e_erased": "ఈ వివరాలు తొలగించబడ్డాయి.",
        "e_chat_ended": "ఈ చాట్ ముగిసింది. దయచేసి మళ్లీ మొదలుపెట్టండి.",
        "e_chat_apply": "దయచేసి ముందు ఏదైనా ఉద్యోగానికి దరఖాస్తు చేయండి; Meera మీ రెజ్యూమ్ అడుగుతుంది.",
        "e_too_many": "చాలా ఎక్కువ సందేశాలు. దయచేసి తర్వాత మళ్లీ ప్రయత్నించండి.",
        "e_token_bad": "ఈ టోకెన్ చెల్లదు",
        "e_no_interview": "మీకు ఏ ఇంటర్వ్యూ బుక్ కాలేదు",
        "status_link": "{job} ({code}) కోసం మీ దరఖాస్తు, తర్వాతి దశలు ఇక్కడ చూడవచ్చు: {link}",
    },
    "kn": {
        "e_page": "ಈ ಉದ್ಯೋಗ ಪುಟ ಇಲ್ಲ",
        "e_job_closed": "ಈ ಉದ್ಯೋಗ ಈಗ ತೆರೆದಿಲ್ಲ",
        "e_name": "ದಯವಿಟ್ಟು ನಿಮ್ಮ ಪೂರ್ಣ ಹೆಸರು ನೀಡಿ",
        "e_consent": "ಅರ್ಜಿ ಹಾಕಲು ದಯವಿಟ್ಟು ಸೂಚನೆಗೆ ಒಪ್ಪಿಗೆ ನೀಡಿ",
        "e_email": "name@example.com ಹಾಗಿರುವ ಇ-ಮೇಲ್ ವಿಳಾಸ",
        "e_answer": "ದಯವಿಟ್ಟು ಈ ಪ್ರಶ್ನೆಗೆ ಉತ್ತರಿಸಿ",
        "e_answers": "ಉತ್ತರಗಳನ್ನು ಓದಲು ಆಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.",
        "e_phone": "ದಯವಿಟ್ಟು ಮೊಬೈಲ್ ಸಂಖ್ಯೆ ನೀಡಿ (ಇಲ್ಲಿಯದಲ್ಲದಿದ್ದರೆ ದೇಶದ ಕೋಡ್ ಜೊತೆ)",
        "e_resume_type": "ದಯವಿಟ್ಟು PDF, Word ಫೈಲ್ ಅಥವಾ ಫೋಟೋ (JPG / PNG) ನೀಡಿ",
        "e_resume_size": "ಫೈಲ್ {mb} MB ಗಿಂತ ಹೆಚ್ಚು ಇರಬಾರದು",
        "e_resume_bad": "ಈ ಫೈಲ್ {ext} ಫೈಲ್‌ನಂತೆ ಕಾಣುತ್ತಿಲ್ಲ",
        "e_otp_first": "ಮೊದಲು ಕೋಡ್ ಕೇಳಿ.",
        "e_otp_expired": "ಈ ಕೋಡ್‌ನ ಅವಧಿ ಮುಗಿದಿದೆ. ಹೊಸದನ್ನು ಕೇಳಿ.",
        "e_otp_wrong": "ಆ ಕೋಡ್ ಸರಿಯಿಲ್ಲ. ಇನ್ನೂ {left} ಪ್ರಯತ್ನಗಳು ಉಳಿದಿವೆ.",
        "e_otp_wrong_format": "ದಯವಿಟ್ಟು ಸಂದೇಶದಲ್ಲಿರುವ 6 ಅಂಕಿಯ ಕೋಡ್ ನೀಡಿ.",
        "e_otp_locked": "ತುಂಬಾ ತಪ್ಪು ಕೋಡ್‌ಗಳು. ದಯವಿಟ್ಟು 15 ನಿಮಿಷ ಕಾದು, ನಂತರ ಹೊಸ ಕೋಡ್ ಕೇಳಿ.",
        "e_otp_wait": "ಈಗಷ್ಟೇ ಕೋಡ್ ಕಳುಹಿಸಲಾಗಿದೆ. {n} ಸೆಕೆಂಡುಗಳ ನಂತರ ಹೊಸದನ್ನು ಕೇಳಬಹುದು.",
        "e_otp_hour": "ಒಂದು ಗಂಟೆಯಲ್ಲಿ ತುಂಬಾ ಕೋಡ್‌ಗಳನ್ನು ಕೇಳಲಾಗಿದೆ. ದಯವಿಟ್ಟು ನಂತರ ಪ್ರಯತ್ನಿಸಿ.",
        "e_otp_send": "ಈಗ ಕೋಡ್ ಕಳುಹಿಸಲು ಆಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಒಂದು ನಿಮಿಷದ ನಂತರ ಪ್ರಯತ್ನಿಸಿ.",
        "e_link_bad": "ಈ ಲಿಂಕ್ ಸರಿಯಿಲ್ಲ. ಸಂದೇಶದಲ್ಲಿನ ಪೂರ್ತಿ ಲಿಂಕ್ ತೆರೆದಿದ್ದೀರಾ ಎಂದು ಪರಿಶೀಲಿಸಿ.",
        "e_link_expired": "ಈ ಲಿಂಕ್‌ನ ಅವಧಿ ಮುಗಿದಿದೆ. WhatsApp ನಲ್ಲಿ ಅಥವಾ ಉದ್ಯೋಗ ಪುಟದಲ್ಲಿ ಹೊಸ ಲಿಂಕ್ ಕೇಳಿ.",
        "e_erased": "ಈ ವಿವರಗಳನ್ನು ಅಳಿಸಲಾಗಿದೆ.",
        "e_chat_ended": "ಈ ಚಾಟ್ ಮುಗಿದಿದೆ. ದಯವಿಟ್ಟು ಮತ್ತೆ ಶುರು ಮಾಡಿ.",
        "e_chat_apply": "ದಯವಿಟ್ಟು ಮೊದಲು ಒಂದು ಉದ್ಯೋಗಕ್ಕೆ ಅರ್ಜಿ ಹಾಕಿ; Meera ನಿಮ್ಮ ರೆಸ್ಯೂಮ್ ಕೇಳುತ್ತಾರೆ.",
        "e_too_many": "ತುಂಬಾ ಸಂದೇಶಗಳು. ದಯವಿಟ್ಟು ನಂತರ ಪ್ರಯತ್ನಿಸಿ.",
        "e_token_bad": "ಈ ಟೋಕನ್ ಸರಿಯಿಲ್ಲ",
        "e_no_interview": "ನಿಮಗೆ ಯಾವುದೇ ಸಂದರ್ಶನ ಬುಕ್ ಆಗಿಲ್ಲ",
        "status_link": "{job} ({code}) ಗಾಗಿ ನಿಮ್ಮ ಅರ್ಜಿ ಮತ್ತು ಅದರ ಮುಂದಿನ ಹಂತಗಳನ್ನು ಇಲ್ಲಿ ನೋಡಬಹುದು: {link}",
    },
    "bn": {
        "e_page": "এই চাকরির পাতাটি নেই",
        "e_job_closed": "এই চাকরিটি আর খোলা নেই",
        "e_name": "আপনার পুরো নাম দিন",
        "e_consent": "আবেদন করতে নোটিশে রাজি হন",
        "e_email": "name@example.com-এর মতো একটা ই-মেল ঠিকানা",
        "e_answer": "এই প্রশ্নের উত্তর দিন",
        "e_answers": "উত্তরগুলো পড়া যায়নি। আবার চেষ্টা করুন।",
        "e_phone": "একটা মোবাইল নম্বর দিন (এখানকার না হলে দেশের কোড সহ)",
        "e_resume_type": "PDF, Word ফাইল বা ছবি (JPG / PNG) দিন",
        "e_resume_size": "ফাইলটা {mb} MB-এর মধ্যে হতে হবে",
        "e_resume_bad": "এই ফাইলটা {ext} ফাইল বলে মনে হচ্ছে না",
        "e_otp_first": "আগে একটা কোড চান।",
        "e_otp_expired": "এই কোডের মেয়াদ শেষ। নতুন একটা চান।",
        "e_otp_wrong": "কোডটা ঠিক নয়। আর {left} বার চেষ্টা করা যাবে।",
        "e_otp_wrong_format": "মেসেজে আসা 6 সংখ্যার কোডটা দিন।",
        "e_otp_locked": "অনেকবার ভুল কোড দেওয়া হয়েছে। 15 মিনিট অপেক্ষা করুন, তারপর নতুন কোড চান।",
        "e_otp_wait": "এইমাত্র একটা কোড পাঠানো হয়েছে। {n} সেকেন্ড পরে নতুন কোড চাইতে পারবেন।",
        "e_otp_hour": "এক ঘণ্টায় অনেক বেশি কোড চাওয়া হয়েছে। পরে আবার চেষ্টা করুন।",
        "e_otp_send": "এখন কোড পাঠানো গেল না। এক মিনিট পরে আবার চেষ্টা করুন।",
        "e_link_bad": "এই লিংকটা ঠিক নয়। মেসেজ থেকে পুরো লিংকটা খুলেছেন কিনা দেখে নিন।",
        "e_link_expired": "এই লিংকের মেয়াদ শেষ। WhatsApp-এ বা চাকরির পাতায় আমাদের কাছে নতুন লিংক চান।",
        "e_erased": "এই তথ্য মুছে ফেলা হয়েছে।",
        "e_chat_ended": "এই চ্যাট শেষ হয়ে গেছে। আবার শুরু করুন।",
        "e_chat_apply": "আগে কোনো চাকরির জন্য আবেদন করুন; Meera আপনার বায়োডাটা চাইবে।",
        "e_too_many": "অনেক বেশি মেসেজ। পরে আবার চেষ্টা করুন।",
        "e_token_bad": "এই টোকেনটা ঠিক নয়",
        "e_no_interview": "আপনার কোনো ইন্টারভিউ বুক করা নেই",
        "status_link": "{job} ({code})-এর জন্য আপনার আবেদন আর পরের ধাপ এখানে দেখতে পারেন: {link}",
    },
    "ml": {
        "e_page": "ഈ കരിയർ പേജ് നിലവിലില്ല",
        "e_job_closed": "ഈ ജോലിയിലേക്ക് ഇനി അപേക്ഷിക്കാനാവില്ല",
        "e_name": "ദയവായി നിങ്ങളുടെ മുഴുവൻ പേര് എഴുതൂ",
        "e_consent": "അപേക്ഷിക്കാൻ ദയവായി അറിയിപ്പ് അംഗീകരിക്കൂ",
        "e_email": "name@example.com പോലെയുള്ള ഒരു ഇ-മെയിൽ വിലാസം എഴുതൂ",
        "e_answer": "ദയവായി ഈ ചോദ്യത്തിന് ഉത്തരം നൽകൂ",
        "e_answers": "ഉത്തരങ്ങൾ വായിക്കാനായില്ല. ദയവായി വീണ്ടും ശ്രമിക്കൂ.",
        "e_phone": "ദയവായി ഒരു മൊബൈൽ നമ്പർ എഴുതൂ (മറ്റൊരു രാജ്യത്തേതാണെങ്കിൽ രാജ്യ കോഡോടെ)",
        "e_resume_type": "ദയവായി PDF, Word ഫയൽ അല്ലെങ്കിൽ ഫോട്ടോ (JPG / PNG) നൽകൂ",
        "e_resume_size": "ഫയൽ {mb} MB വരെ മാത്രമേ ആകാവൂ",
        "e_resume_bad": "ഈ ഫയൽ ഒരു {ext} ഫയൽ ആണെന്ന് തോന്നുന്നില്ല",
        "e_otp_first": "ആദ്യം ഒരു കോഡ് ചോദിക്കൂ.",
        "e_otp_expired": "ഈ കോഡിന്റെ സമയം കഴിഞ്ഞു. പുതിയ കോഡ് ചോദിക്കൂ.",
        "e_otp_wrong": "ആ കോഡ് ശരിയല്ല. ഇനി {left} ശ്രമങ്ങൾ ബാക്കി.",
        "e_otp_wrong_format": "ദയവായി മെസേജിൽ വന്ന 6 അക്ക കോഡ് എഴുതൂ.",
        "e_otp_locked": "ഒരുപാട് തവണ തെറ്റായ കോഡ്. 15 മിനിറ്റ് കാത്തിരുന്ന ശേഷം പുതിയ കോഡ് ചോദിക്കൂ.",
        "e_otp_wait": "ഇപ്പോൾ ഒരു കോഡ് അയച്ചു. {n} സെക്കൻഡ് കഴിഞ്ഞ് പുതിയത് ചോദിക്കാം.",
        "e_otp_hour": "ഒരു മണിക്കൂറിൽ ഒരുപാട് കോഡുകൾ ചോദിച്ചു. ദയവായി പിന്നീട് വീണ്ടും ശ്രമിക്കൂ.",
        "e_otp_send": "ഇപ്പോൾ കോഡ് അയയ്ക്കാനായില്ല. ഒരു മിനിറ്റ് കഴിഞ്ഞ് വീണ്ടും ശ്രമിക്കൂ.",
        "e_link_bad": "ഈ ലിങ്ക് ശരിയല്ല. മെസേജിലെ മുഴുവൻ ലിങ്കും തുറന്നോ എന്ന് നോക്കൂ.",
        "e_link_expired": "ഈ ലിങ്കിന്റെ സമയം കഴിഞ്ഞു. WhatsApp-ലോ കരിയർ പേജിലോ പുതിയ ലിങ്ക് ചോദിക്കൂ.",
        "e_erased": "ഈ വിവരങ്ങൾ മായ്ച്ചുകളഞ്ഞു.",
        "e_chat_ended": "ഈ ചാറ്റ് അവസാനിച്ചു. ദയവായി വീണ്ടും തുടങ്ങൂ.",
        "e_chat_apply": "ആദ്യം ഒരു ജോലിക്ക് അപേക്ഷിക്കൂ; Meera നിങ്ങളുടെ ബയോഡാറ്റ ചോദിക്കും.",
        "e_too_many": "ഒരുപാട് മെസേജുകൾ. ദയവായി പിന്നീട് വീണ്ടും ശ്രമിക്കൂ.",
        "e_token_bad": "ഈ ടോക്കൺ ശരിയല്ല",
        "e_no_interview": "നിങ്ങൾക്ക് ഇന്റർവ്യൂ ഒന്നും ബുക്ക് ചെയ്തിട്ടില്ല",
        "status_link": "{job} ({code}) ജോലിക്കുള്ള നിങ്ങളുടെ അപേക്ഷയും അടുത്ത ഘട്ടങ്ങളും ഇവിടെ കാണാം: {link}",
    },
    "ur": {
        "e_page": "نوکریوں کا یہ صفحہ موجود نہیں",
        "e_job_closed": "یہ نوکری اب کھلی نہیں",
        "e_name": "براہ کرم اپنا پورا نام لکھیں",
        "e_consent": "درخواست دینے کے لیے براہ کرم نوٹس سے اتفاق کریں",
        "e_email": "ای میل کا پتا جیسے name@example.com",
        "e_answer": "براہ کرم اس سوال کا جواب دیں",
        "e_answers": "جواب پڑھے نہیں جا سکے۔ براہ کرم دوبارہ کوشش کریں۔",
        "e_phone": "براہ کرم موبائل نمبر لکھیں (اگر یہاں کا نہیں تو ملک کے کوڈ کے ساتھ)",
        "e_resume_type": "براہ کرم PDF، Word فائل یا فوٹو (JPG / PNG) دیں",
        "e_resume_size": "فائل {mb} MB تک ہونی چاہیے",
        "e_resume_bad": "یہ فائل {ext} فائل نہیں لگتی",
        "e_otp_first": "پہلے کوڈ مانگیں۔",
        "e_otp_expired": "اس کوڈ کی مدت ختم ہو گئی۔ نیا مانگیں۔",
        "e_otp_wrong": "یہ کوڈ درست نہیں۔ {left} کوششیں باقی۔",
        "e_otp_wrong_format": "براہ کرم پیغام والا 6 ہندسوں کا کوڈ لکھیں۔",
        "e_otp_locked": "بہت زیادہ غلط کوڈ۔ براہ کرم 15 منٹ رکیں، پھر نیا کوڈ مانگیں۔",
        "e_otp_wait": "ابھی کوڈ بھیجا گیا ہے۔ آپ {n} سیکنڈ میں نیا مانگ سکتے ہیں۔",
        "e_otp_hour": "ایک گھنٹے میں بہت زیادہ کوڈ مانگے گئے۔ براہ کرم بعد میں کوشش کریں۔",
        "e_otp_send": "ابھی ہم کوڈ نہیں بھیج سکے۔ براہ کرم ایک منٹ بعد کوشش کریں۔",
        "e_link_bad": "یہ لنک درست نہیں۔ دیکھیں کہ آپ نے پیغام سے پورا لنک کھولا ہے۔",
        "e_link_expired": "اس لنک کی مدت ختم ہو گئی۔ WhatsApp پر یا نوکریوں کے صفحے پر ہم سے نیا لنک مانگیں۔",
        "e_erased": "یہ تفصیلات مٹا دی گئی ہیں۔",
        "e_chat_ended": "یہ چیٹ ختم ہو گئی ہے۔ براہ کرم دوبارہ شروع کریں۔",
        "e_chat_apply": "براہ کرم پہلے کسی نوکری کے لیے درخواست دیں؛ میرا آپ سے ریزیومے مانگے گی۔",
        "e_too_many": "بہت زیادہ پیغام۔ براہ کرم بعد میں کوشش کریں۔",
        "e_token_bad": "یہ ٹوکن درست نہیں",
        "e_no_interview": "آپ کا کوئی انٹرویو بک نہیں",
        "status_link": "آپ {job} ({code}) کے لیے اپنی درخواست اور اس کے اگلے قدم یہاں دیکھ سکتے ہیں: {link}",
    },
})
recruit_texts.add({
    "hi": {"applied_known": "{job} ({code}) के लिए आपका आवेदन हमारे पास है। अगले कदम हम आपके फ़ोन पर भेजेंगे।",
           "e_name_formula": "नाम = + - या @ से शुरू नहीं हो सकता"},
    "ar": {"applied_known": "لدينا طلبك لوظيفة {job} ({code}). سنرسل الخطوات التالية إلى هاتفك.",
           "e_name_formula": "لا يمكن أن يبدأ الاسم بـ = أو + أو - أو @"},
})


def err(field: str, msg: str, status: int = 422) -> HTTPException:
    return HTTPException(status, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def lang_of(lang: str | None) -> str:
    return lang if lang in LANGS else "en"


def header_lang(accept: str | None) -> str | None:
    """The first of en / hi / ar in an Accept-Language header, by its q order."""
    best = []
    for i, part in enumerate((accept or "")[:300].split(",")):
        tag, _, q = part.strip().partition(";")
        code = tag.strip().lower().split("-")[0]
        try:
            weight = float(q.strip()[2:]) if q.strip().startswith("q=") else 1.0
        except ValueError:
            weight = 0.0
        if code in LANGS and weight > 0:
            best.append((-weight, i, code))
    return min(best)[2] if best else None


def pick_lang(*given: str | None, accept: str | None = None, default: str = "en") -> str:
    return next((g for g in given if g in LANGS), None) or header_lang(accept) or default


def tx_err(lang: str, field: str, key: str, status: int = 422, **kw) -> HTTPException:
    return err(field, t(lang_of(lang), key, **kw), status)


# ─────────────────────────────────────────────── jobs

def entity_or_404(db: Session, entity_id: int, lang: str = "en") -> LegalEntity:
    e = db.query(LegalEntity).execution_options(skip_scope=True).filter(LegalEntity.id == entity_id).first()
    if e is None or not e.is_active:
        raise HTTPException(404, t(lang_of(lang), "e_page"))
    return e


def default_entity(db: Session) -> LegalEntity | None:
    q = db.query(LegalEntity).execution_options(skip_scope=True).filter(LegalEntity.is_active == True)  # noqa: E712
    return q.filter(LegalEntity.is_default == True).first() or q.order_by(LegalEntity.id).first()  # noqa: E712


def company_name(e: LegalEntity) -> str:
    return e.legal_name or e.name


def is_live(v: Vacancy, today: date | None = None) -> bool:
    today = today or date.today()
    return (v.status == "open" and v.is_public and (v.opens_on is None or v.opens_on <= today)
            and (v.closes_on is None or v.closes_on >= today))


def _live_query(db: Session, entity_id: int):
    return (db.query(Vacancy).execution_options(skip_scope=True)
            .filter(Vacancy.entity_id == entity_id, Vacancy.status == "open", Vacancy.is_public == True))  # noqa: E712


def _shift_name(db: Session, shift_id: int | None) -> str | None:
    if not shift_id:
        return None
    from app.models.shift import Shift
    s = db.query(Shift).execution_options(skip_scope=True).filter(Shift.id == shift_id).first()
    return s.name if s else None


def _site(db: Session, v: Vacancy) -> Location | None:
    return db.query(Location).execution_options(skip_scope=True).filter(Location.id == v.location_id).first()


STOP = {"job", "jobs", "vacancy", "vacancies", "opening", "openings", "work", "any", "in", "at", "near", "for",
        "the", "a", "an", "i", "want", "need", "show", "me", "please", "is", "are", "there", "find", "looking",
        "available", "of", "and", "or", "to", "do", "you", "have", "with", "shift", "what", "which", "list", "all",
        "नौकरी", "नौकरियाँ", "नौकरियां", "काम", "चाहिए", "मुझे", "में", "की", "के", "का", "है", "क्या", "कोई", "और",
        "वाली", "वाला", "शिफ्ट", "शिफ़्ट",
        "وظيفة", "وظائف", "عمل", "أريد", "اريد", "في", "هل", "يوجد", "عن", "من", "على", "ابحث", "الوظائف", "وردية"}


def words_of(text: str | None) -> list[str]:
    return [w for w in WORD.findall((text or "").lower()) if len(w) >= 2 and w not in STOP]


def localized(v: Vacancy, lang: str) -> dict:
    tr = (v.i18n or {}).get(lang) or {}
    return {"title": tr.get("title") or v.title, "description": tr.get("description") or v.description or ""}


def open_vacancies(db: Session, entity_id: int, q: str | None = None, location_id: int | None = None) -> list[Vacancy]:
    rows = [v for v in _live_query(db, entity_id).order_by(Vacancy.id.desc()).limit(500) if is_live(v)]
    if location_id:
        rows = [v for v in rows if v.location_id == location_id]
    want = words_of(q)
    if not want:
        return rows
    scored = []
    for v in rows:
        site = _site(db, v)
        hay = " ".join([v.title, v.designation, v.description or "", v.code,
                        " ".join(str((x or {}).get("title") or "") for x in (v.i18n or {}).values()),
                        site.name if site else "", (site.state or "") if site else "",
                        _shift_name(db, v.shift_id) or ""]).lower()
        hits = sum(1 for w in want if w in hay)
        if hits:
            scored.append((hits, v))
    scored.sort(key=lambda x: -x[0])
    return [v for _, v in scored]


def live_vacancy(db: Session, entity_id: int, code: str, lang: str = "en") -> Vacancy:
    v = (db.query(Vacancy).execution_options(skip_scope=True)
         .filter(Vacancy.entity_id == entity_id, Vacancy.code == (code or "").strip().upper()).first())
    if v is None or not is_live(v):
        raise HTTPException(404, t(lang_of(lang), "e_job_closed"))
    return v


def _q_text(q: dict, lang: str) -> tuple[str, list]:
    tr = (q.get("i18n") or {}).get(lang)
    text, opts = q.get("text") or "", list(q.get("options") or [])
    if isinstance(tr, str) and tr:
        text = tr
    elif isinstance(tr, dict):
        text = tr.get("text") or text
        if isinstance(tr.get("options"), list) and len(tr["options"]) == len(opts):
            return text, [{"value": o, "label": l} for o, l in zip(opts, tr["options"])]
    return text, [{"value": o, "label": o} for o in opts]


def question_view(q: dict, lang: str) -> dict:
    """A screening question as the candidate sees it: never its knock-out rule."""
    text, opts = _q_text(q, lang)
    return {"id": q.get("id"), "text": text, "kind": q.get("kind") or "text", "options": opts,
            "required": bool(q.get("required") or q.get("knockout"))}


def job_view(db: Session, v: Vacancy, lang: str = "en", full: bool = False) -> dict:
    lang = lang_of(lang)
    site = _site(db, v)
    loc = localized(v, lang)
    out = {"code": v.code, "title": loc["title"], "designation": v.designation,
           "summary": re.sub(r"\s+", " ", loc["description"])[:200],
           "location": {"id": site.id, "name": site.name, "state": site.state} if site else None,
           "employment_type": v.employment_type, "shift": _shift_name(db, v.shift_id), "openings": v.openings,
           "pay_text": rc.pay_text(v, lang), "pay_basis": v.pay_basis, "currency": v.currency,
           "pay_per": t(lang, f"per_{v.pay_basis}"), "experience_min": v.experience_min, "education": v.education,
           "closes_on": v.closes_on.isoformat() if v.closes_on else None,
           "posted_on": (v.opens_on or v.created_at.date()).isoformat() if (v.opens_on or v.created_at) else None,
           "apply_url": rc.public_url(f"/careers/{v.entity_id}/jobs/{v.code}")}
    if full:
        out["description"] = loc["description"]
        out["skills"] = [s.get("name") for s in (v.skills or []) if s.get("name")]
        out["questions"] = [question_view(q, lang) for q in (v.questions or []) if q.get("id")]
        out["jsonld"] = jsonld(db, v)
    return out


def jsonld(db: Session, v: Vacancy) -> dict:
    """schema.org JobPosting for Google for Jobs; validThrough drops it once the job closes."""
    e = db.query(LegalEntity).execution_options(skip_scope=True).filter(LegalEntity.id == v.entity_id).first()
    site = _site(db, v)
    posted = v.opens_on or (v.created_at.date() if v.created_at else date.today())
    until = v.closes_on or (date.today() + timedelta(days=30))
    desc = escape(v.description or v.title).replace("\n", "<br>")
    out = {"@context": "https://schema.org/", "@type": "JobPosting", "title": v.title, "description": desc,
           "identifier": {"@type": "PropertyValue", "name": company_name(e) if e else "", "value": v.code},
           "datePosted": posted.isoformat(), "validThrough": f"{until.isoformat()}T23:59:59",
           "employmentType": EMPLOYMENT.get(v.employment_type, "FULL_TIME"),
           "hiringOrganization": {"@type": "Organization", "name": company_name(e) if e else ""},
           "jobLocation": {"@type": "Place", "address": {
               "@type": "PostalAddress", "addressLocality": site.name if site else "",
               "addressRegion": (site.state or "") if site else "", "addressCountry": e.country if e else ""}},
           "directApply": True, "url": rc.public_url(f"/careers/{v.entity_id}/jobs/{v.code}")}
    if v.openings:
        out["totalJobOpenings"] = v.openings
    if v.experience_min:
        out["experienceRequirements"] = {"@type": "OccupationalExperienceRequirements",
                                         "monthsOfExperience": int(v.experience_min * 12)}
    high = v.pay_max or v.pay_target
    if v.pay_disclosure in ("up_to", "range") and high:
        value = {"@type": "QuantitativeValue", "unitText": UNIT.get(v.pay_basis, "MONTH")}
        if v.pay_disclosure == "range" and v.pay_min:
            value.update(minValue=v.pay_min, maxValue=high)
        else:
            value["maxValue"] = high
        out["baseSalary"] = {"@type": "MonetaryAmount", "currency": v.currency, "value": value}
    return out


def sitemap_xml(db: Session, entity_id: int) -> str:
    urls = [(rc.public_url(f"/careers/{entity_id}"), date.today())]
    for v in open_vacancies(db, entity_id):
        urls.append((rc.public_url(f"/careers/{entity_id}/jobs/{v.code}"), (v.updated_at or v.created_at).date()))
    body = "".join(f"<url><loc>{escape(u)}</loc><lastmod>{d.isoformat()}</lastmod></url>" for u, d in urls)
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</urlset>')


def careers_home(db: Session, e: LegalEntity) -> dict:
    from app.services import candidates
    sites = {}
    for v in open_vacancies(db, e.id):
        site = _site(db, v)
        if site:
            sites[site.id] = {"id": site.id, "name": site.name, "state": site.state}
    s = rc.settings_of(db)
    # same-site path: an absolute public URL breaks the image on another host name (CSP img-src self)
    logo = f"/api/public/careers/{e.id}/logo" if logo_file(e) else None
    return {"entity_id": e.id, "company": company_name(e), "country": e.country, "logo": logo,
            "sites": list(sites.values()), "languages": [x for x in LANGS if x in recruit_texts.TEXTS], "assistant_name": s["assistant_name"],
            "otp_required": candidates.otp_required(db), "consent_version": s["consent_version"],
            "retention_months": {"application": s["application_months"], "pool": s["pool_months"]}}


def logo_file(e: LegalEntity) -> tuple[str, str] | None:
    """(path, media type) of the company's logo in BRANDING_DIR: the file named by registration "logo",
    else entity-<id>.png|jpg|webp, else logo.png|jpg|webp (all companies)."""
    named = os.path.basename(str((e.registration or {}).get("logo") or ""))
    names = ([named] if named else []) + [f"{stem}{ext}" for stem in (f"entity-{e.id}", "logo") for ext in LOGO_TYPES]
    for name in names:
        ext = os.path.splitext(name)[1].lower()
        path = os.path.join(BRANDING_DIR, name)
        if ext in LOGO_TYPES and os.path.isfile(path) and 0 < os.path.getsize(path) <= LOGO_MAX + 64:
            return path, LOGO_TYPES[ext][0]
    return None


def logo_bytes(e: LegalEntity) -> tuple[bytes, str] | None:
    from app.services import filestore
    found = logo_file(e)
    if not found:
        return None
    try:
        data = filestore.read(found[0])
    except Exception:  # noqa: BLE001
        log.warning("careers: logo unreadable", exc_info=True)
        return None
    magic = next(m for mt, m in LOGO_TYPES.values() if mt == found[1])
    return (data, found[1]) if data.startswith(magic) and len(data) <= LOGO_MAX else None


# ─────────────────────────────────────────────── phone codes

class OtpError(HTTPException):
    def __init__(self, status: int, key: str, msg, left: int | None = None, retry: int | None = None):
        super().__init__(status, msg, headers={"Retry-After": str(retry)} if retry else None)
        self.key, self.left = key, left


def normal_phone(db: Session, entity_id: int, phone: str | None, lang: str = "en") -> str:
    from app.services import messaging
    p = messaging.e164(phone, rc.country_of(db, entity_id)) if rc.digits(phone) else None
    if not p or not 8 <= len(rc.digits(p)) <= 15:
        raise tx_err(lang, "phone", "e_phone")
    return p


def _otp_row(db: Session, entity_id: int, phone: str) -> MeeraSession:
    s = (db.query(MeeraSession).execution_options(skip_scope=True)
         .filter(MeeraSession.entity_id == entity_id, MeeraSession.channel == "otp", MeeraSession.phone == phone).first())
    if s is None:
        s = MeeraSession(entity_id=entity_id, channel="otp", phone=phone, state={})
        db.add(s)
        db.flush()
    return s


def _locked(s: MeeraSession, now: datetime, lang: str = "en") -> None:
    until = (s.state or {}).get("locked_until")
    if until and until > now.timestamp():
        raise OtpError(429, "locked", t(lang_of(lang), "e_otp_locked"), retry=int(until - now.timestamp()))


def _code_err(status: int, key: str, lang: str, left: int | None = None) -> OtpError:
    msg = t(lang_of(lang), f"e_otp_{key}", left=left)
    return OtpError(status, key, [{"loc": ["body", "code"], "msg": msg, "type": "value_error"}], left=left)


def send_otp(db: Session, entity_id: int, phone: str, lang: str = "en", name: str = "") -> dict:
    from app.services import candidates, messaging
    lang = lang_of(lang)
    phone = normal_phone(db, entity_id, phone, lang)
    if not candidates.otp_required(db):
        return {"sent_to": None, "resend_in": 0, "otp_required": False}
    now = datetime.utcnow()
    s = _otp_row(db, entity_id, phone)
    _locked(s, now, lang)
    st = dict(s.state or {})
    pending = bool(s.otp_sha256) and s.otp_expires_at and s.otp_expires_at > now
    if pending and now.timestamp() - st.get("sent_at", 0) < OTP_GAP:
        wait = OTP_GAP - int(now.timestamp() - st.get("sent_at", 0))
        raise OtpError(429, "wait", t(lang, "e_otp_wait", n=wait), retry=wait)
    recent = [x for x in st.get("sends", []) if now.timestamp() - x < 3600]
    if len(recent) >= OTP_PER_HOUR:
        raise OtpError(429, "hour", t(lang, "e_otp_hour"), retry=900)
    code = f"{secrets.randbelow(1_000_000):06d}"
    s.otp_sha256, s.otp_expires_at, s.otp_fails = rc.sha(f"{s.id}:{code}"), now + OTP_TTL, s.otp_fails or 0
    s.state = {**st, "sent_at": now.timestamp(), "sends": [*recent, now.timestamp()]}
    db.commit()
    sent = messaging.notify_phone(db, phone, rc.country_of(db, entity_id), "applicant_otp", lang=lang,
                                  name=(name or "").split(" ")[0], code=code)
    if sent is None:
        raise OtpError(503, "send_failed", t(lang, "e_otp_send"))
    return {"sent_to": "•••• " + rc.digits(phone)[-4:], "resend_in": OTP_GAP, "otp_required": True}


def verify_otp(db: Session, entity_id: int, phone: str, code: str | None, lang: str = "en",
               consume: bool = True) -> bool:
    """True once the code is right (it works once unless consume=False); raises OtpError otherwise.
    A wrong code counts towards the lock either way. No code needed when messaging is off (False)."""
    from app.services import candidates
    phone = normal_phone(db, entity_id, phone, lang)
    if not candidates.otp_required(db):
        return False
    now = datetime.utcnow()
    s = _otp_row(db, entity_id, phone)
    _locked(s, now, lang)
    if not s.otp_sha256 or not s.otp_expires_at:
        raise _code_err(409, "first", lang)
    if s.otp_expires_at < now:
        raise _code_err(410, "expired", lang)
    if not hmac.compare_digest(s.otp_sha256, rc.sha(f"{s.id}:{rc.digits(code)}")):
        s.otp_fails = (s.otp_fails or 0) + 1
        left = MAX_FAILS - s.otp_fails
        if left <= 0:
            s.otp_fails, s.otp_sha256 = 0, None
            s.state = {**(s.state or {}), "locked_until": (now + LOCK).timestamp()}
            db.commit()
            raise OtpError(429, "locked", t(lang_of(lang), "e_otp_locked"), retry=int(LOCK.total_seconds()))
        db.commit()
        raise _code_err(422, "wrong", lang, left=left)
    if consume:
        s.otp_sha256, s.otp_fails, s.verified_at = None, 0, now
        db.commit()
    return True


def check_otp(db: Session, entity_id: int, phone: str, code: str | None, lang: str = "en") -> dict:
    """The form's early check: the code is right (still usable once by apply), or the same errors as apply."""
    lang = lang_of(lang)
    if not re.fullmatch(r"\d{6}", rc.digits(code or "")):
        from app.services import candidates
        if candidates.otp_required(db):
            normal_phone(db, entity_id, phone, lang)
            raise _code_err(422, "wrong_format", lang)
    ok = verify_otp(db, entity_id, phone, code, lang, consume=False)
    return {"ok": True, "otp_required": ok}


# ─────────────────────────────────────────────── answers and screening

YES = {"yes", "y", "haan", "han", "ha", "ji", "हाँ", "हां", "हा", "जी", "نعم", "ايوه", "أيوه", "true", "1"} | WORDS["yes"]
NO = {"no", "n", "nahi", "nahin", "नहीं", "नही", "ना", "لا", "false", "0"} | WORDS["no"]


def to_number(text) -> float | None:
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        return float(text)
    s = str(text or "").translate(DIGITS).lower().replace(",", "").replace("٬", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(k|lakh|lac|लाख|ألف|الف)?", s)
    if not m:
        return None
    n = float(m.group(1))
    mult = {"k": 1000, "ألف": 1000, "الف": 1000, "lakh": 100000, "lac": 100000, "लाख": 100000}.get(m.group(2) or "", 1)
    return n * mult


def yes_no(text) -> str | None:
    if isinstance(text, bool):
        return "yes" if text else "no"
    s = str(text or "").strip().lower().strip(".!?")
    if s in ("yes", "no"):
        return s
    if s in YES or s.startswith("yes") or s.startswith("हाँ") or s.startswith("نعم"):
        return "yes"
    if s in NO or s.startswith("no ") or s.startswith("नहीं") or s.startswith("لا "):
        return "no"
    return None


def normal_answer(q: dict, raw, lang: str = "en"):
    """The answer as stored (yes / no, a number, the option's English value, text); None if it doesn't fit."""
    kind = q.get("kind") or "text"
    if kind == "yes_no":
        return yes_no(raw)
    if kind == "number":
        n = to_number(raw)
        return None if n is None else (int(n) if n == int(n) else n)
    if kind == "choice":
        _, opts = _q_text(q, lang)
        s = str(raw or "").strip()
        if s.isdecimal() and 1 <= int(s) <= len(opts):
            return opts[int(s) - 1]["value"]
        for o in opts:
            if s.lower() in (str(o["value"]).lower(), str(o["label"]).lower()):
                return o["value"]
        return None
    s = str(raw or "").strip()
    return s[:500] if s else None


def summary_of(app: Application, outcome: str) -> str:
    v = app.vacancy
    qs = {q.get("id"): q.get("text") for q in (v.questions or [])}
    parts = [f"{qs.get(k, k)}: {val}" for k, val in (app.answers or {}).items()]
    pay = app.expected_pay or app.applicant.expected_pay
    return (f"Screening: {outcome}. " + "; ".join(parts)
            + (f". Expected pay {rc.money(pay, v.currency)}" if pay else "")
            + (f". Match {app.score}%" if app.score is not None else ""))[:4000]


def screen(db: Session, app: Application) -> str:
    """passed (shortlisted: the job's instant booking) / screened (§70: HR review, screening passed) / needs_hr (HR
    review) / failed (knock-out end) / asking (answers missing)."""
    r = rc.evaluate(db, app)
    if r["knockout"]:
        if rc.settings_of(db)["meera_knockout"]:
            rc.move(db, app, "rejected", reason=f"Knock-out answer ({r['knockout']})", reason_code="knockout")
            db.flush()
            rc.set_retention(db, app.applicant)          # closed now: the deletion date starts
            out = "failed"
        else:
            app.screening, app.hr_reason = "needs_hr", "knockout_review"
            rc.move(db, app, "hr_review")
            out = "needs_hr"
    elif r["missing"]:
        rc.move(db, app, "screening")
        out = "asking"
    elif app.screening == "needs_hr":
        rc.move(db, app, "hr_review")
        out = "needs_hr"
    elif app.vacancy.instant_booking:                    # §70: the job lets candidates book right after screening
        rc.move(db, app, "shortlisted")
        out = "passed"
    else:                                                # §70: "Screened"; a person decides the shortlist
        rc.move(db, app, "hr_review")
        out = "screened"
    app.summary = summary_of(app, "passed" if out == "screened" else out)
    return out


# ─────────────────────────────────────────────── resumes

def check_resume(filename: str, data: bytes, lang: str = "en") -> tuple[str, str]:
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in RESUME_TYPES:
        raise tx_err(lang, "resume", "e_resume_type")
    if not data or len(data) > RESUME_MAX:
        raise tx_err(lang, "resume", "e_resume_size", mb=RESUME_MAX // (1024 * 1024))
    magic = {".pdf": (b"%PDF",), ".docx": (b"PK",), ".doc": (b"\xd0\xcf\x11\xe0",), ".jpg": (b"\xff\xd8",),
             ".jpeg": (b"\xff\xd8",), ".png": (b"\x89PNG",), ".webp": (b"RIFF",)}[ext]
    if not data.startswith(magic) or (ext == ".webp" and data[8:12] != b"WEBP"):
        raise tx_err(lang, "resume", "e_resume_bad", ext=ext.lstrip(".").upper())
    return ext, RESUME_TYPES[ext]


def store_resume(db: Session, a, filename: str, data: bytes, lang: str = "en") -> ApplicantFile:
    from app.services import filestore
    ext, mime = check_resume(filename, data, lang)
    path = os.path.join(rc.FILES_DIR, str(a.id), f"{uuid.uuid4().hex}{ext}")
    filestore.write(path, data)
    import hashlib
    f = ApplicantFile(applicant_id=a.id, kind="resume", filename=os.path.basename(filename)[:200] or f"resume{ext}",
                      path=path, mime=mime, size=len(data), sha256=hashlib.sha256(data).hexdigest())
    db.add(f)
    db.flush()
    if PARSE_IN_BACKGROUND:
        _parse_after_commit(db, a.id, f.id)
    else:
        parse_resume(db, a, f)
    return f


PARSE_IN_BACKGROUND = True        # the local model may take a minute: a public request doesn't wait for it


def parse_resume(db: Session, a, f: ApplicantFile, ocr_now: bool = False) -> bool:
    """29 C's parser (resume_parse.parse); without it the file waits (parse_status "none") for HR's Parse."""
    try:
        from app.services import resume_parse
    except ImportError:
        return False
    if not hasattr(resume_parse, "parse"):
        return False
    try:
        resume_parse.parse(db, a, f, ocr_now=ocr_now)
        return True
    except Exception:  # noqa: BLE001  (the resume is kept; HR can parse it again)
        log.warning("careers: resume parse failed", exc_info=True)
        return False


def rescore(db: Session, a) -> None:
    """After a background read: the open applications' match score again; the screening already decided stays."""
    for app in a.applications:
        if app.stage in rc.OPEN_STAGES:
            keep = (app.screening, app.hr_reason, app.knockout_failed)
            rc.evaluate(db, app)
            app.screening, app.hr_reason, app.knockout_failed = keep


def _parse_after_commit(db: Session, applicant_id: int, file_id: int) -> None:
    import threading

    from sqlalchemy import event

    def work():
        from app.core.database import SessionLocal
        from app.models.recruit import Applicant
        s = SessionLocal()
        try:
            a = s.query(Applicant).execution_options(skip_scope=True).filter(Applicant.id == applicant_id).first()
            f = s.query(ApplicantFile).execution_options(skip_scope=True).filter(ApplicantFile.id == file_id).first()
            if a is not None and f is not None and not a.erased_at and parse_resume(s, a, f, ocr_now=True):
                rescore(s, a)
                s.commit()
        except Exception:  # noqa: BLE001
            log.warning("careers: background parse failed", exc_info=True)
        finally:
            s.close()

    event.listen(db, "after_commit", lambda _s: threading.Thread(target=work, daemon=True).start(), once=True)


# ─────────────────────────────────────────────── the careers page's form

def apply_form(db: Session, entity_id: int, *, name: str, phone: str, code: str | None, email: str | None,
               vacancy_code: str, answers: dict, consent: bool, pool_consent: bool, language: str, src: str | None,
               expected_pay: float | None = None, resume: tuple[str, bytes] | None = None) -> dict:
    lang = lang_of(language)
    name = re.sub(r"\s+", " ", name or "").strip()
    if len(name) < 2 or len(name) > 120:
        raise tx_err(lang, "name", "e_name")
    if name.startswith(FORMULA_START):
        raise tx_err(lang, "name", "e_name_formula")
    if not consent:
        raise tx_err(lang, "consent", "e_consent")
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email.strip()):
        raise tx_err(lang, "email", "e_email")
    v = live_vacancy(db, entity_id, vacancy_code, lang)
    clean = {}
    for q in v.questions or []:
        qid = q.get("id")
        if not qid:
            continue
        if qid in (answers or {}) and answers[qid] not in (None, ""):
            val = normal_answer(q, answers[qid], lang)
            if val is None:
                raise tx_err(lang, f"answers.{qid}", "e_answer")
            clean[qid] = val
        elif q.get("required") or q.get("knockout"):
            raise tx_err(lang, f"answers.{qid}", "e_answer")
    if resume is not None:
        check_resume(*resume, lang=lang)
    phone = normal_phone(db, entity_id, phone, lang)
    verified = verify_otp(db, entity_id, phone, code, lang)
    from app.services.recruit_channels import tracked_post
    post = tracked_post(db, v, src)                                  # §80 D1: a named channel's own link
    source = post.channel if post else src if src in CHANNELS else "careers"
    # QA-01: only the phone finds an existing person; without a code their record is not changed or shown
    trusted = verified or rc.find_applicant(db, entity_id, phone, None) is None
    a, made = rc.upsert_applicant(db, entity_id, name=name, phone=phone, email=email, language=lang, source=source,
                                  source_detail=(post.channel_name or None) if post else
                                  None if src in CHANNELS or not src else str(src)[:150],
                                  consent=True, pool_consent=bool(pool_consent), match_email=False, trusted=trusted)
    if verified:
        a.phone_verified_at = datetime.utcnow()
    if trusted:
        a.language = lang
    app, new = rc.apply(db, a, v, source=source, answers=clean, expected_pay=expected_pay, update=trusted,
                        channel_post_id=post.id if post else None)
    if resume is not None and trusted:
        store_resume(db, a, *resume, lang=lang)
    outcome = screen(db, app) if new else "already"
    job = localized(v, lang)["title"]
    text = (t(lang, "applied", name=a.name.split(" ")[0], job=job, code=v.code) if trusted
            else t(lang, "applied_known", job=job, code=v.code))
    rc.add_message(db, a, text, "meera", channel="web", application=app)
    token = rc.new_link(db, a, "status", days=180) if trusted or (new and a.phone) else None
    db.commit()
    if new and a.phone:
        url = rc.public_url(f"/careers/link/{token}")
        rc.tell(db, a, t(a.language or lang, "status_link", job=job, code=v.code, link=url), application=app,
                author="meera")
        db.commit()
    out = {"ok": True, "code": v.code, "new": new, "outcome": outcome, "stage": app.stage, "message": text}
    if trusted:
        out.update(status_token=token, status_url=rc.public_url(f"/careers/link/{token}"))
    return out


# ─────────────────────────────────────────────── the candidate's link

STAGE_KEYS = {"applied": "st_applied", "screening": "st_review", "hr_review": "st_review",
              "shortlisted": "st_shortlisted", "interview": "st_interview", "selected": "st_selected",
              "rejected": "st_rejected", "withdrawn": "st_withdrawn", "on_hold": "st_on_hold"}


def stage_label(stage: str, lang: str) -> str:
    return t(lang, STAGE_KEYS.get(stage, "st_review"))


def interview_view(db: Session, iv: Interview, lang: str) -> dict:
    """A booked interview as the candidate sees it: UTC, the site's local time and a label in their language."""
    from app.services import recruit_interviews as ri
    v = iv.application.vacancy
    tz = ri.vacancy_tz(db, v)
    local = ri.to_local(iv.starts_at, tz)
    r = next(iter(ri.rounds_of(v)[iv.round_no - 1:iv.round_no]), None) if iv.round_no else None
    name = ri.round_name({**r, "name": iv.round_name}, lang) if r else iv.round_name
    return {"at": ri.iso(iv.starts_at), "local": local.isoformat(timespec="minutes"), "label": ri.label(local, lang),
            "timezone": tz, "minutes": iv.minutes, "mode": iv.mode, "place": iv.place, "round": name}


def applications_view(db: Session, a, lang: str) -> list[dict]:
    lang = lang_of(lang)
    out = []
    for app in sorted(a.applications, key=lambda x: x.id, reverse=True):
        v = app.vacancy
        nxt = (db.query(Interview).execution_options(skip_scope=True)
               .filter(Interview.application_id == app.id, Interview.status == "scheduled",
                       Interview.starts_at >= datetime.utcnow()).order_by(Interview.starts_at).first())
        out.append({"code": v.code, "title": localized(v, lang)["title"], "stage": app.stage,
                    "stage_text": stage_label(app.stage, lang), "applied_at": app.applied_at.isoformat(),
                    "interview": interview_view(db, nxt, lang) if nxt else None})
    return out


def link_error(e: HTTPException, lang: str) -> HTTPException:
    """rc.open_link's refusal in the candidate's language; X-Reason says which (the text is translated)."""
    key, reason = ("e_link_expired", "expired") if e.status_code == 410 else ("e_link_bad", "invalid")
    return HTTPException(e.status_code, t(lang_of(lang), key), headers={"X-Reason": reason})


def _open_any(db: Session, raw: str, lang: str = "en"):
    last = None
    for purpose in ("status", "erase"):
        try:
            return rc.open_link(db, raw, purpose)
        except HTTPException as e:
            last = e
            if e.status_code == 410:
                raise link_error(e, lang) from None
    raise link_error(last, lang)


def link_view(db: Session, raw: str, lang: str | None = None, accept: str | None = None) -> dict:
    """The status page; lang (else the candidate's own language) for stage texts, job titles and interview times."""
    a = _link_applicant(db, raw, pick_lang(lang, accept=accept))
    lang = pick_lang(lang, a.language)
    e = db.query(LegalEntity).execution_options(skip_scope=True).filter(LegalEntity.id == a.entity_id).first()
    return {"name": a.name, "language": lang, "company": company_name(e) if e else "",
            "entity_id": a.entity_id, "pool_consent": a.pool_consent,
            "delete_after": a.delete_after.isoformat() if a.delete_after else None,
            "applications": applications_view(db, a, lang)}


def _link_applicant(db: Session, raw: str, lang: str = "en"):
    from app.models.recruit import Applicant
    l = _open_any(db, raw, lang)
    a = db.query(Applicant).execution_options(skip_scope=True).filter(Applicant.id == l.applicant_id).first()
    if a is None or a.erased_at:
        raise HTTPException(410, t(lang_of(lang), "e_erased"), headers={"X-Reason": "erased"})
    return a


def link_keep(db: Session, raw: str, lang: str = "en") -> dict:
    a = _link_applicant(db, raw, lang)
    a.pool_consent, a.pool_consent_at, a.last_activity_at = True, datetime.utcnow(), datetime.utcnow()
    a.deletion_notice_at = None
    rc.set_retention(db, a)
    rc.add_message(db, a, "The candidate asked to be kept in the talent pool (link).", "system")
    db.commit()
    return {"ok": True, "pool_consent": True, "delete_after": a.delete_after.isoformat() if a.delete_after else None}


def link_erase(db: Session, raw: str, lang: str | None = None) -> dict:
    a = _link_applicant(db, raw, lang_of(lang))
    lang = pick_lang(lang, a.language)
    rc.erase(db, a, why="candidate")
    db.commit()
    return {"ok": True, "message": t(lang, "erased")}


def parse_answers(raw: str | None, lang: str = "en") -> dict:
    if not raw:
        return {}
    try:
        val = json.loads(raw)
    except ValueError:
        raise tx_err(lang, "answers", "e_answers") from None
    if not isinstance(val, dict):
        raise tx_err(lang, "answers", "e_answers")
    return {str(k)[:60]: v for k, v in list(val.items())[:50]}
