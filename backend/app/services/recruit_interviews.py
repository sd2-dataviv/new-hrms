"""
Roadmap 29 E: interviews from vacancies.

  rounds_of / criteria_of      the vacancy's rounds (name, kind, minutes, mode, interviewers, scorecard)
  bulk_slots / suggest         open times HR makes; free times from the interviewers' shifts, leave, holidays
  open_slots / book / cancel   what a candidate (or Meera, or HR) picks; atomic, no overbooking
  reschedule / set_status      a new time (counted), done / no-show / cancelled
  send_reminders / close_drives  the scheduler: day before and 2 h before; drive no-shows at day end
  save_scorecard / panel       one interviewer's marks; all rounds side by side
  issue_token / checkin        walk-in drive tokens (numbered per drive, a random code for the QR)
  select / reject              the decision: the existing Candidate (offer flow) or a polite no

Times are stored in UTC (naive) and shown in the vacancy site's timezone.
"""
from __future__ import annotations

import secrets
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.langs import LANGS, RTL
from app.models.employee import Employee
from app.models.location import Location
from app.models.recruit import (MODES, ROUND_KINDS, Applicant, Application, DriveToken, Interview, InterviewSlot,
                                Scorecard, Vacancy, WalkInDrive)
from app.services import recruit_core as rc
from app.services import recruit_texts
from app.services.recruit_texts import t

CLOSED = ("selected", "rejected", "withdrawn")
LEAD = timedelta(hours=1)                 # the default notice; §70: Hiring Settings (recruit_panel.notice)
MAX_CANDIDATE_MOVES = 3
DAY, TWO_H = timedelta(hours=24), timedelta(hours=2)
RECOMMENDATIONS = ("strong_yes", "yes", "no", "strong_no")
TOKEN_STATUSES = ("issued", "checked_in", "tested", "done", "no_show")
DRIVE_STATUSES = ("planned", "running", "done", "cancelled")
DEFAULT_ROUND = {"name": "Interview", "kind": "hr", "minutes": 30, "mode": "in_person", "interviewer_ids": [],
                 "scorecard": []}

recruit_texts.add({
    "en": {
        "interview_booked": "{name}, your {round} interview for {job} is booked for {when}. {where}",
        "interview_moved": "{name}, your {round} interview for {job} is now on {when}. {where}",
        "interview_cancelled": "{name}, your {round} interview for {job} on {when} is cancelled. We will tell you the next step.",
        "interview_reminder_day": "Reminder, {name}: your {round} interview for {job} is on {when}. {where}",
        "interview_reminder_2h": "{name}, your {round} interview for {job} starts at {time} today. {where}",
        "interview_invite": "{name}, please pick a time for your {round} interview for {job}: {link}",
        "where_in_person": "Place: {place}", "where_video": "Video link: {place}",
        "where_phone": "We will call you on this number.",
        "drive_token": "{name}, your token for {drive} on {date} from {time} is number {number}. Show it at the gate: {link}",
        "selected": "Congratulations, {name}! You are selected for {job}. We will send your offer letter soon.",
        "book_title": "Pick your interview time", "book_none": "No times are open right now. We will send you new times soon.",
        "book_done": "Your interview is booked", "book_change": "Change the time", "book_cancel": "Cancel the interview",
        "book_minutes": "{n} minutes", "mode_in_person": "In person", "mode_phone": "Phone call", "mode_video": "Video call",
        "book_too_many": "You have changed the time {n} times. Please message us to change it again.",
        "slot_full": "This time was just taken. Please pick another one.",
        "slot_gone": "This time is not open any more. Please pick another one.",
        "app_closed": "This application is closed.",
    },
    "hi": {
        "interview_booked": "{name}, {job} के लिए आपका {round} इंटरव्यू {when} पर तय हो गया है। {where}",
        "interview_moved": "{name}, {job} के लिए आपका {round} इंटरव्यू अब {when} पर है। {where}",
        "interview_cancelled": "{name}, {job} के लिए {when} का आपका {round} इंटरव्यू रद्द हो गया है। अगला कदम हम आपको बताएँगे।",
        "interview_reminder_day": "याद दिलाना, {name}: {job} के लिए आपका {round} इंटरव्यू {when} पर है। {where}",
        "interview_reminder_2h": "{name}, {job} के लिए आपका {round} इंटरव्यू आज {time} बजे शुरू होगा। {where}",
        "interview_invite": "{name}, {job} के {round} इंटरव्यू के लिए समय चुनें: {link}",
        "where_in_person": "जगह: {place}", "where_video": "वीडियो लिंक: {place}",
        "where_phone": "हम आपको इसी नंबर पर कॉल करेंगे।",
        "drive_token": "{name}, {date} को {time} से {drive} के लिए आपका टोकन नंबर {number} है। गेट पर इसे दिखाएँ: {link}",
        "selected": "बधाई हो, {name}! {job} के लिए आपका चयन हो गया है। ऑफ़र लेटर हम जल्द भेजेंगे।",
        "book_title": "इंटरव्यू का समय चुनें", "book_none": "अभी कोई समय खाली नहीं है। नए समय हम जल्द भेजेंगे।",
        "book_done": "आपका इंटरव्यू तय हो गया है", "book_change": "समय बदलें", "book_cancel": "इंटरव्यू रद्द करें",
        "book_minutes": "{n} मिनट", "mode_in_person": "आमने-सामने", "mode_phone": "फ़ोन कॉल", "mode_video": "वीडियो कॉल",
        "book_too_many": "आप {n} बार समय बदल चुके हैं। फिर से बदलने के लिए हमें संदेश भेजें।",
        "slot_full": "यह समय अभी-अभी भर गया। कृपया दूसरा समय चुनें।",
        "slot_gone": "यह समय अब खाली नहीं है। कृपया दूसरा समय चुनें।",
        "app_closed": "यह आवेदन बंद हो चुका है।",
    },
    "ar": {
        "interview_booked": "مرحباً {name}، تم حجز مقابلة {round} لوظيفة {job} في {when}. {where}",
        "interview_moved": "مرحباً {name}، تم تغيير موعد مقابلة {round} لوظيفة {job} إلى {when}. {where}",
        "interview_cancelled": "مرحباً {name}، تم إلغاء مقابلة {round} لوظيفة {job} في {when}. سنخبرك بالخطوة التالية.",
        "interview_reminder_day": "تذكير يا {name}: مقابلة {round} لوظيفة {job} في {when}. {where}",
        "interview_reminder_2h": "مرحباً {name}، تبدأ مقابلة {round} لوظيفة {job} اليوم الساعة {time}. {where}",
        "interview_invite": "مرحباً {name}، اختر موعد مقابلة {round} لوظيفة {job}: {link}",
        "where_in_person": "المكان: {place}", "where_video": "رابط الفيديو: {place}",
        "where_phone": "سنتصل بك على هذا الرقم.",
        "drive_token": "مرحباً {name}، رقمك في {drive} يوم {date} من الساعة {time} هو {number}. اعرضه عند البوابة: {link}",
        "selected": "مبروك يا {name}! تم اختيارك لوظيفة {job}. سنرسل لك خطاب العرض قريباً.",
        "book_title": "اختر موعد المقابلة", "book_none": "لا توجد مواعيد متاحة الآن. سنرسل لك مواعيد جديدة قريباً.",
        "book_done": "تم حجز مقابلتك", "book_change": "تغيير الموعد", "book_cancel": "إلغاء المقابلة",
        "book_minutes": "{n} دقيقة", "mode_in_person": "حضورياً", "mode_phone": "مكالمة هاتفية", "mode_video": "مكالمة فيديو",
        "book_too_many": "غيّرت الموعد {n} مرات. راسلنا لتغييره مرة أخرى.",
        "slot_full": "تم حجز هذا الموعد للتو. اختر موعداً آخر من فضلك.",
        "slot_gone": "هذا الموعد لم يعد متاحاً. اختر موعداً آخر من فضلك.",
        "app_closed": "هذا الطلب مغلق.",
    },
    "mr": {
        "interview_booked": "{name}, {job} साठी तुमची {round} मुलाखत {when} ला बुक झाली आहे. {where}",
        "interview_moved": "{name}, {job} साठी तुमची {round} मुलाखत आता {when} ला आहे. {where}",
        "interview_cancelled": ("{name}, {job} साठी {when} ची तुमची {round} मुलाखत रद्द झाली आहे. पुढचा टप्पा "
                                "आम्ही कळवू."),
        "interview_reminder_day": "आठवण, {name}: {job} साठी तुमची {round} मुलाखत {when} ला आहे. {where}",
        "interview_reminder_2h": "{name}, {job} साठी तुमची {round} मुलाखत आज {time} ला सुरू होईल. {where}",
        "interview_invite": "{name}, {job} साठी तुमच्या {round} मुलाखतीची वेळ कृपया निवडा: {link}",
        "where_in_person": "ठिकाण: {place}",
        "where_video": "व्हिडिओ लिंक: {place}",
        "where_phone": "आम्ही तुम्हाला याच नंबरवर कॉल करू.",
        "drive_token": ("{name}, {date} रोजी {time} पासून {drive} साठी तुमचा टोकन नंबर {number} आहे. तो गेटवर "
                        "दाखवा: {link}"),
        "selected": "अभिनंदन, {name}! {job} साठी तुमची निवड झाली आहे. तुमचे ऑफर लेटर आम्ही लवकरच पाठवू.",
        "book_title": "मुलाखतीची वेळ निवडा",
        "book_none": "सध्या कोणतीही वेळ उपलब्ध नाही. आम्ही लवकरच नवीन वेळा पाठवू.",
        "book_done": "तुमची मुलाखत बुक झाली आहे",
        "book_change": "वेळ बदला",
        "book_cancel": "मुलाखत रद्द करा",
        "book_minutes": "{n} मिनिटे",
        "mode_in_person": "प्रत्यक्ष भेटून",
        "mode_phone": "फोन कॉल",
        "mode_video": "व्हिडिओ कॉल",
        "book_too_many": "तुम्ही {n} वेळा वेळ बदलली आहे. पुन्हा बदलण्यासाठी कृपया आम्हाला मेसेज करा.",
        "slot_full": "ही वेळ आत्ताच कोणीतरी घेतली. कृपया दुसरी वेळ निवडा.",
        "slot_gone": "ही वेळ आता उपलब्ध नाही. कृपया दुसरी वेळ निवडा.",
        "app_closed": "हा अर्ज बंद झाला आहे.",
    },
    "ta": {
        "interview_booked": "{name}, {job} வேலைக்கான உங்கள் {round} நேர்காணல் {when}-க்கு புக் ஆனது. {where}",
        "interview_moved": "{name}, {job} வேலைக்கான உங்கள் {round} நேர்காணல் இப்போது {when}. {where}",
        "interview_cancelled": ("{name}, {when} அன்று {job} வேலைக்கான உங்கள் {round} நேர்காணல் ரத்து "
                                "செய்யப்பட்டது. அடுத்த படியைச் சொல்வோம்."),
        "interview_reminder_day": "நினைவூட்டல், {name}: {job} வேலைக்கான உங்கள் {round} நேர்காணல் {when}. {where}",
        "interview_reminder_2h": ("{name}, {job} வேலைக்கான உங்கள் {round} நேர்காணல் இன்று {time}-க்குத் "
                                  "தொடங்கும். {where}"),
        "interview_invite": ("{name}, {job} வேலைக்கான உங்கள் {round} நேர்காணலுக்கு ஒரு நேரத்தைத் "
                             "தேர்ந்தெடுக்கவும்: {link}"),
        "where_in_person": "இடம்: {place}",
        "where_video": "வீடியோ லிங்க்: {place}",
        "where_phone": "இந்த எண்ணுக்கு அழைப்போம்.",
        "drive_token": ("{name}, {date} அன்று {time} முதல் நடக்கும் {drive}-க்கான உங்கள் டோக்கன் எண் {number}. "
                        "கேட்டில் காட்டவும்: {link}"),
        "selected": ("வாழ்த்துகள், {name}! {job} வேலைக்குத் தேர்வாகியுள்ளீர்கள். உங்கள் ஆஃபர் கடிதத்தை விரைவில் "
                     "அனுப்புவோம்."),
        "book_title": "உங்கள் நேர்காணல் நேரத்தைத் தேர்ந்தெடுங்கள்",
        "book_none": "இப்போது நேரங்கள் காலியாக இல்லை. விரைவில் புதிய நேரங்களை அனுப்புவோம்.",
        "book_done": "உங்கள் நேர்காணல் புக் செய்யப்பட்டது",
        "book_change": "நேரத்தை மாற்று",
        "book_cancel": "நேர்காணலை ரத்து செய்",
        "book_minutes": "{n} நிமிடங்கள்",
        "mode_in_person": "நேரில்",
        "mode_phone": "போன் அழைப்பு",
        "mode_video": "வீடியோ அழைப்பு",
        "book_too_many": "நேரத்தை {n} முறை மாற்றிவிட்டீர்கள். மீண்டும் மாற்ற எங்களுக்குச் செய்தி அனுப்புங்கள்.",
        "slot_full": "இந்த நேரம் இப்போதுதான் எடுக்கப்பட்டது. வேறு நேரத்தைத் தேர்ந்தெடுக்கவும்.",
        "slot_gone": "இந்த நேரம் இனி காலியாக இல்லை. வேறு நேரத்தைத் தேர்ந்தெடுக்கவும்.",
        "app_closed": "இந்த விண்ணப்பம் மூடப்பட்டது.",
    },
    "te": {
        "interview_booked": "{name}, {job} కోసం మీ {round} ఇంటర్వ్యూ {when}కి ఖరారైంది. {where}",
        "interview_moved": "{name}, {job} కోసం మీ {round} ఇంటర్వ్యూ ఇప్పుడు {when}కి మారింది. {where}",
        "interview_cancelled": "{name}, {when}న {job} కోసం మీ {round} ఇంటర్వ్యూ రద్దయింది. తర్వాతి దశ మీకు చెబుతాం.",
        "interview_reminder_day": "గుర్తు, {name}: {job} కోసం మీ {round} ఇంటర్వ్యూ {when}న ఉంది. {where}",
        "interview_reminder_2h": "{name}, {job} కోసం మీ {round} ఇంటర్వ్యూ ఈరోజు {time}కి మొదలవుతుంది. {where}",
        "interview_invite": "{name}, {job} కోసం మీ {round} ఇంటర్వ్యూకి దయచేసి ఒక సమయం ఎంచుకోండి: {link}",
        "where_in_person": "చోటు: {place}",
        "where_video": "వీడియో లింక్: {place}",
        "where_phone": "ఈ నంబర్‌కి మేము కాల్ చేస్తాం.",
        "drive_token": ("{name}, {date}న {time} నుండి {drive} కోసం మీ టోకెన్ నంబర్ {number}. గేట్ దగ్గర "
                        "చూపించండి: {link}"),
        "selected": "అభినందనలు, {name}! {job} కోసం మీరు ఎంపికయ్యారు. త్వరలో మీ ఆఫర్ లెటర్ పంపుతాం.",
        "book_title": "మీ ఇంటర్వ్యూ సమయం ఎంచుకోండి",
        "book_none": "ప్రస్తుతం ఖాళీ సమయాలు లేవు. త్వరలో కొత్త సమయాలు పంపుతాం.",
        "book_done": "మీ ఇంటర్వ్యూ ఖరారైంది",
        "book_change": "సమయం మార్చండి",
        "book_cancel": "ఇంటర్వ్యూ రద్దు చేయండి",
        "book_minutes": "{n} నిమిషాలు",
        "mode_in_person": "నేరుగా వచ్చి",
        "mode_phone": "ఫోన్ కాల్",
        "mode_video": "వీడియో కాల్",
        "book_too_many": "మీరు సమయాన్ని {n} సార్లు మార్చారు. మళ్లీ మార్చడానికి దయచేసి మాకు మెసేజ్ చేయండి.",
        "slot_full": "ఈ సమయాన్ని ఇప్పుడే వేరేవారు తీసుకున్నారు. దయచేసి వేరే సమయం ఎంచుకోండి.",
        "slot_gone": "ఈ సమయం ఇప్పుడు ఖాళీ లేదు. దయచేసి వేరే సమయం ఎంచుకోండి.",
        "app_closed": "ఈ దరఖాస్తు ముగిసింది.",
    },
    "kn": {
        "interview_booked": "{name}, {job} ಗಾಗಿ ನಿಮ್ಮ {round} ಸಂದರ್ಶನ {when} ಕ್ಕೆ ಬುಕ್ ಆಗಿದೆ. {where}",
        "interview_moved": "{name}, {job} ಗಾಗಿ ನಿಮ್ಮ {round} ಸಂದರ್ಶನ ಈಗ {when} ಕ್ಕೆ ಇದೆ. {where}",
        "interview_cancelled": ("{name}, {when} ರ {job} ಗಾಗಿ ನಿಮ್ಮ {round} ಸಂದರ್ಶನ ರದ್ದಾಗಿದೆ. ಮುಂದಿನ ಹಂತವನ್ನು "
                                "ತಿಳಿಸುತ್ತೇವೆ."),
        "interview_reminder_day": "ಜ್ಞಾಪನೆ, {name}: {job} ಗಾಗಿ ನಿಮ್ಮ {round} ಸಂದರ್ಶನ {when} ಕ್ಕೆ ಇದೆ. {where}",
        "interview_reminder_2h": "{name}, {job} ಗಾಗಿ ನಿಮ್ಮ {round} ಸಂದರ್ಶನ ಇಂದು {time} ಕ್ಕೆ ಶುರುವಾಗುತ್ತದೆ. {where}",
        "interview_invite": "{name}, {job} ಗಾಗಿ ನಿಮ್ಮ {round} ಸಂದರ್ಶನಕ್ಕೆ ದಯವಿಟ್ಟು ಒಂದು ಸಮಯ ಆರಿಸಿ: {link}",
        "where_in_person": "ಸ್ಥಳ: {place}",
        "where_video": "ವೀಡಿಯೊ ಲಿಂಕ್: {place}",
        "where_phone": "ನಾವು ಈ ಸಂಖ್ಯೆಗೆ ಕರೆ ಮಾಡುತ್ತೇವೆ.",
        "drive_token": ("{name}, {date} ರಂದು {time} ರಿಂದ ನಡೆಯುವ {drive} ಗೆ ನಿಮ್ಮ ಟೋಕನ್ ಸಂಖ್ಯೆ {number}. "
                        "ಗೇಟ್‌ನಲ್ಲಿ ತೋರಿಸಿ: {link}"),
        "selected": "ಅಭಿನಂದನೆಗಳು, {name}! ನೀವು {job} ಗೆ ಆಯ್ಕೆಯಾಗಿದ್ದೀರಿ. ಶೀಘ್ರದಲ್ಲೇ ನಿಮ್ಮ ಆಫರ್ ಲೆಟರ್ ಕಳುಹಿಸುತ್ತೇವೆ.",
        "book_title": "ನಿಮ್ಮ ಸಂದರ್ಶನದ ಸಮಯ ಆರಿಸಿ",
        "book_none": "ಈಗ ಯಾವುದೇ ಸಮಯ ಖಾಲಿ ಇಲ್ಲ. ಶೀಘ್ರದಲ್ಲೇ ಹೊಸ ಸಮಯಗಳನ್ನು ಕಳುಹಿಸುತ್ತೇವೆ.",
        "book_done": "ನಿಮ್ಮ ಸಂದರ್ಶನ ಬುಕ್ ಆಗಿದೆ",
        "book_change": "ಸಮಯ ಬದಲಿಸಿ",
        "book_cancel": "ಸಂದರ್ಶನ ರದ್ದು ಮಾಡಿ",
        "book_minutes": "{n} ನಿಮಿಷಗಳು",
        "mode_in_person": "ನೇರವಾಗಿ ಬಂದು",
        "mode_phone": "ಫೋನ್ ಕರೆ",
        "mode_video": "ವೀಡಿಯೊ ಕರೆ",
        "book_too_many": "ನೀವು ಸಮಯವನ್ನು {n} ಬಾರಿ ಬದಲಿಸಿದ್ದೀರಿ. ಮತ್ತೆ ಬದಲಿಸಲು ದಯವಿಟ್ಟು ನಮಗೆ ಸಂದೇಶ ಕಳುಹಿಸಿ.",
        "slot_full": "ಈ ಸಮಯವನ್ನು ಈಗಷ್ಟೇ ಬೇರೆಯವರು ತೆಗೆದುಕೊಂಡಿದ್ದಾರೆ. ದಯವಿಟ್ಟು ಬೇರೆ ಸಮಯ ಆರಿಸಿ.",
        "slot_gone": "ಈ ಸಮಯ ಈಗ ಖಾಲಿ ಇಲ್ಲ. ದಯವಿಟ್ಟು ಬೇರೆ ಸಮಯ ಆರಿಸಿ.",
        "app_closed": "ಈ ಅರ್ಜಿ ಮುಚ್ಚಿದೆ.",
    },
    "bn": {
        "interview_booked": "{name}, {job}-এর জন্য আপনার {round} ইন্টারভিউ {when}-এ বুক হয়েছে। {where}",
        "interview_moved": "{name}, {job}-এর জন্য আপনার {round} ইন্টারভিউ এখন {when}-এ। {where}",
        "interview_cancelled": ("{name}, {when}-এ {job}-এর জন্য আপনার {round} ইন্টারভিউ বাতিল হয়েছে। পরের ধাপ "
                                "আমরা জানাব।"),
        "interview_reminder_day": "মনে করিয়ে দিচ্ছি, {name}: {job}-এর জন্য আপনার {round} ইন্টারভিউ {when}-এ। {where}",
        "interview_reminder_2h": "{name}, {job}-এর জন্য আপনার {round} ইন্টারভিউ আজ {time}-এ শুরু। {where}",
        "interview_invite": "{name}, {job}-এর জন্য আপনার {round} ইন্টারভিউয়ের একটা সময় বেছে নিন: {link}",
        "where_in_person": "জায়গা: {place}",
        "where_video": "ভিডিও লিংক: {place}",
        "where_phone": "আমরা এই নম্বরে আপনাকে ফোন করব।",
        "drive_token": "{name}, {date}-এ {time} থেকে {drive}-এর জন্য আপনার টোকেন নম্বর {number}। গেটে দেখান: {link}",
        "selected": "অভিনন্দন, {name}! {job}-এর জন্য আপনি নির্বাচিত হয়েছেন। শীঘ্রই আপনার অফার লেটার পাঠাব।",
        "book_title": "ইন্টারভিউয়ের সময় বেছে নিন",
        "book_none": "এখন কোনো সময় খালি নেই। শীঘ্রই আমরা আপনাকে নতুন সময় পাঠাব।",
        "book_done": "আপনার ইন্টারভিউ বুক হয়েছে",
        "book_change": "সময় বদলান",
        "book_cancel": "ইন্টারভিউ বাতিল করুন",
        "book_minutes": "{n} মিনিট",
        "mode_in_person": "সামনাসামনি",
        "mode_phone": "ফোন কল",
        "mode_video": "ভিডিও কল",
        "book_too_many": "আপনি {n} বার সময় বদলেছেন। আবার বদলাতে আমাদের মেসেজ করুন।",
        "slot_full": "এই সময়টা এইমাত্র কেউ নিয়ে নিয়েছেন। অন্য একটা বেছে নিন।",
        "slot_gone": "এই সময়টা আর খালি নেই। অন্য একটা বেছে নিন।",
        "app_closed": "এই আবেদনটি বন্ধ হয়ে গেছে।",
    },
    "ml": {
        "interview_booked": "{name}, {job} ജോലിക്കുള്ള നിങ്ങളുടെ {round} ഇന്റർവ്യൂ {when}-ന് ഉറപ്പിച്ചു. {where}",
        "interview_moved": "{name}, {job} ജോലിക്കുള്ള നിങ്ങളുടെ {round} ഇന്റർവ്യൂ ഇനി {when}-ന് ആണ്. {where}",
        "interview_cancelled": ("{name}, {when}-ന് നിശ്ചയിച്ചിരുന്ന {job} ജോലിക്കുള്ള നിങ്ങളുടെ {round} ഇന്റർവ്യൂ "
                                "റദ്ദാക്കി. അടുത്ത ഘട്ടം ഞങ്ങൾ അറിയിക്കാം."),
        "interview_reminder_day": ("ഓർമ്മപ്പെടുത്തൽ, {name}: {job} ജോലിക്കുള്ള നിങ്ങളുടെ {round} ഇന്റർവ്യൂ "
                                   "{when}-ന് ആണ്. {where}"),
        "interview_reminder_2h": ("{name}, {job} ജോലിക്കുള്ള നിങ്ങളുടെ {round} ഇന്റർവ്യൂ ഇന്ന് {time}-ന് "
                                  "തുടങ്ങും. {where}"),
        "interview_invite": "{name}, {job} ജോലിക്കുള്ള {round} ഇന്റർവ്യൂവിന് ഒരു സമയം തിരഞ്ഞെടുക്കൂ: {link}",
        "where_in_person": "സ്ഥലം: {place}",
        "where_video": "വീഡിയോ ലിങ്ക്: {place}",
        "where_phone": "ഈ നമ്പറിൽ ഞങ്ങൾ നിങ്ങളെ വിളിക്കും.",
        "drive_token": ("{name}, {date}-ന് {time} മുതൽ നടക്കുന്ന {drive}-നുള്ള നിങ്ങളുടെ ടോക്കൺ നമ്പർ {number} "
                        "ആണ്. ഗേറ്റിൽ ഇത് കാണിക്കൂ: {link}"),
        "selected": "അഭിനന്ദനങ്ങൾ, {name}! {job} ജോലിക്ക് നിങ്ങളെ തിരഞ്ഞെടുത്തു. ഓഫർ ലെറ്റർ ഉടൻ അയയ്ക്കാം.",
        "book_title": "ഇന്റർവ്യൂ സമയം തിരഞ്ഞെടുക്കൂ",
        "book_none": "ഇപ്പോൾ ഒഴിവുള്ള സമയങ്ങളില്ല. പുതിയ സമയങ്ങൾ ഉടൻ അയയ്ക്കാം.",
        "book_done": "നിങ്ങളുടെ ഇന്റർവ്യൂ ഉറപ്പിച്ചു",
        "book_change": "സമയം മാറ്റുക",
        "book_cancel": "ഇന്റർവ്യൂ റദ്ദാക്കുക",
        "book_minutes": "{n} മിനിറ്റ്",
        "mode_in_person": "നേരിട്ട്",
        "mode_phone": "ഫോൺ കോൾ",
        "mode_video": "വീഡിയോ കോൾ",
        "book_too_many": "നിങ്ങൾ {n} തവണ സമയം മാറ്റി. വീണ്ടും മാറ്റാൻ ഞങ്ങൾക്ക് സന്ദേശം അയയ്ക്കൂ.",
        "slot_full": "ഈ സമയം ഇപ്പോൾ മറ്റൊരാൾ എടുത്തു. ദയവായി വേറൊരു സമയം തിരഞ്ഞെടുക്കൂ.",
        "slot_gone": "ഈ സമയം ഇനി ലഭ്യമല്ല. ദയവായി വേറൊരു സമയം തിരഞ്ഞെടുക്കൂ.",
        "app_closed": "ഈ അപേക്ഷ ക്ലോസ് ചെയ്തു.",
    },
    "ur": {
        "interview_booked": "{name}، {job} کے لیے آپ کا {round} انٹرویو {when} کے لیے بک ہو گیا ہے۔ {where}",
        "interview_moved": "{name}، {job} کے لیے آپ کا {round} انٹرویو اب {when} کو ہے۔ {where}",
        "interview_cancelled": ("{name}، {job} کے لیے {when} کا آپ کا {round} انٹرویو منسوخ ہو گیا ہے۔ ہم آپ کو "
                                "اگلا قدم بتائیں گے۔"),
        "interview_reminder_day": "یاد دہانی، {name}: {job} کے لیے آپ کا {round} انٹرویو {when} کو ہے۔ {where}",
        "interview_reminder_2h": "{name}، {job} کے لیے آپ کا {round} انٹرویو آج {time} پر شروع ہو گا۔ {where}",
        "interview_invite": "{name}، براہ کرم {job} کے لیے اپنے {round} انٹرویو کا وقت چنیں: {link}",
        "where_in_person": "جگہ: {place}",
        "where_video": "ویڈیو لنک: {place}",
        "where_phone": "ہم آپ کو اسی نمبر پر کال کریں گے۔",
        "drive_token": ("{name}، {date} کو {time} سے {drive} کے لیے آپ کا ٹوکن نمبر {number} ہے۔ گیٹ پر دکھائیں: "
                        "{link}"),
        "selected": "مبارک ہو، {name}! آپ {job} کے لیے منتخب ہو گئے ہیں۔ ہم جلد آپ کو آفر لیٹر بھیجیں گے۔",
        "book_title": "انٹرویو کا وقت چنیں",
        "book_none": "ابھی کوئی وقت خالی نہیں۔ ہم جلد آپ کو نئے وقت بھیجیں گے۔",
        "book_done": "آپ کا انٹرویو بک ہو گیا",
        "book_change": "وقت بدلیں",
        "book_cancel": "انٹرویو منسوخ کریں",
        "book_minutes": "{n} منٹ",
        "mode_in_person": "خود آ کر",
        "mode_phone": "فون کال",
        "mode_video": "ویڈیو کال",
        "book_too_many": "آپ نے {n} بار وقت بدلا ہے۔ دوبارہ بدلنے کے لیے براہ کرم ہمیں پیغام بھیجیں۔",
        "slot_full": "یہ وقت ابھی کسی اور نے لے لیا۔ براہ کرم کوئی اور چنیں۔",
        "slot_gone": "یہ وقت اب خالی نہیں۔ براہ کرم کوئی اور چنیں۔",
        "app_closed": "یہ درخواست بند ہو چکی ہے۔",
    },
})

WEEKDAYS = {"en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
            "hi": ["सोम", "मंगल", "बुध", "गुरु", "शुक्र", "शनि", "रवि"],
            "ar": ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"],
            "mr": ["सोम", "मंगळ", "बुध", "गुरु", "शुक्र", "शनि", "रवि"],
            "ta": ["திங்.", "செவ்.", "புத.", "வியா.", "வெள்.", "சனி", "ஞாயி."],
            "te": ["సోమ", "మంగళ", "బుధ", "గురు", "శుక్ర", "శని", "ఆది"],
            "kn": ["ಸೋಮ", "ಮಂಗಳ", "ಬುಧ", "ಗುರು", "ಶುಕ್ರ", "ಶನಿ", "ಭಾನು"],
            "bn": ["সোম", "মঙ্গল", "বুধ", "বৃহস্পতি", "শুক্র", "শনি", "রবি"],
            "ml": ["തിങ്കൾ", "ചൊവ്വ", "ബുധൻ", "വ്യാഴം", "വെള്ളി", "ശനി", "ഞായർ"],
            "ur": ["پیر", "منگل", "بدھ", "جمعرات", "جمعہ", "ہفتہ", "اتوار"]}
MONTHS = {"en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
          "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर",
                 "दिसंबर"],
          "ar": ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر",
                 "ديسمبر"],
          "mr": ["जाने.", "फेब्रु.", "मार्च", "एप्रि.", "मे", "जून", "जुलै", "ऑग.", "सप्टें.", "ऑक्टो.", "नोव्हें.",
                 "डिसें."],
          "ta": ["ஜன.", "பிப்.", "மார்.", "ஏப்.", "மே", "ஜூன்", "ஜூலை", "ஆக.", "செப்.", "அக்.", "நவ.", "டிச."],
          "te": ["జన", "ఫిబ్ర", "మార్చి", "ఏప్రి", "మే", "జూన్", "జులై", "ఆగ", "సెప్టెం", "అక్టో", "నవం", "డిసెం"],
          "kn": ["ಜನ", "ಫೆಬ್ರ", "ಮಾರ್ಚ್", "ಏಪ್ರಿ", "ಮೇ", "ಜೂನ್", "ಜುಲೈ", "ಆಗ", "ಸೆಪ್ಟೆಂ", "ಅಕ್ಟೋ", "ನವೆಂ", "ಡಿಸೆಂ"],
          "bn": ["জানু", "ফেব্রু", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টে", "অক্টো", "নভে", "ডিসে"],
          "ml": ["ജനു", "ഫെബ്രു", "മാർ", "ഏപ്രി", "മേയ്", "ജൂൺ", "ജൂലൈ", "ഓഗ", "സെപ്", "ഒക്ടോ", "നവം", "ഡിസം"],
          "ur": ["جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون", "جولائی", "اگست", "ستمبر", "اکتوبر", "نومبر",
                 "دسمبر"]}


def utcnow() -> datetime:
    return datetime.utcnow().replace(microsecond=0)


def field_error(field: str, msg: str, status: int = 422) -> HTTPException:
    return HTTPException(status, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


# ─────────────────────────────────────────────── time

def tz_of(db: Session, location_id: int | None = None, entity_id: int | None = None) -> str:
    """The site's timezone, else the company's, else the fallback."""
    from app.models.org import LegalEntity
    from app.services.location_service import FALLBACK_TIMEZONE
    if location_id:
        loc = db.query(Location).filter(Location.id == location_id).execution_options(skip_scope=True).first()
        if loc is not None and loc.timezone:
            return loc.timezone
        entity_id = entity_id or (loc.entity_id if loc else None)
    if entity_id:
        ent = db.query(LegalEntity).filter(LegalEntity.id == entity_id).execution_options(skip_scope=True).first()
        if ent is not None and ent.timezone:
            return ent.timezone
    return FALLBACK_TIMEZONE


def vacancy_tz(db: Session, v: Vacancy) -> str:
    return tz_of(db, v.location_id, v.entity_id)


def to_utc(local: datetime, tz: str) -> datetime:
    if local.tzinfo is not None:
        return local.astimezone(timezone.utc).replace(tzinfo=None)
    return local.replace(tzinfo=ZoneInfo(tz)).astimezone(timezone.utc).replace(tzinfo=None)


def to_local(utc: datetime, tz: str) -> datetime:
    return utc.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(tz)).replace(tzinfo=None)


def day_label(d: date, lang: str = "en") -> str:
    lang = lang if lang in WEEKDAYS else "en"
    return f"{WEEKDAYS[lang][d.weekday()]} {d.day} {MONTHS[lang][d.month - 1]}"


def label(local: datetime, lang: str = "en") -> str:
    return f"{day_label(local.date(), lang)}{'، ' if lang in RTL else ', '}{local:%H:%M}"


def hhmm(value: str, field: str) -> time:
    try:
        h, m = str(value).strip().split(":")
        return time(int(h), int(m))
    except (ValueError, TypeError):
        raise field_error(field, "A time like 09:30") from None


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None


def stamp(dt: datetime | None, tz: str, prefix: str = "") -> dict:
    """A UTC time as the site's local time, its label and the timezone."""
    local = to_local(dt, tz) if dt else None
    return {f"{prefix}local": local.isoformat(timespec="minutes") if local else None,
            f"{prefix}label": label(local) if local else None, "timezone": tz}


# ─────────────────────────────────────────────── rounds

def rounds_of(v: Vacancy) -> list[dict]:
    out = []
    for r in (v.rounds or []) or [DEFAULT_ROUND]:
        r = r if isinstance(r, dict) else {"name": str(r)}
        kind = r.get("kind") if r.get("kind") in ROUND_KINDS else "hr"
        mode = r.get("mode") if r.get("mode") in MODES else "in_person"
        out.append({**r, "name": (r.get("name") or "Interview")[:100], "kind": kind, "mode": mode,
                    "minutes": int(r.get("minutes") or 30), "interviewer_ids": [int(x) for x in r.get("interviewer_ids") or []],
                    "scorecard": list(r.get("scorecard") or [])})
    return out


def round_of(v: Vacancy, n: int) -> dict:
    rs = rounds_of(v)
    if not 1 <= int(n or 0) <= len(rs):
        raise field_error("round_no", f"This job has {len(rs)} round(s)")
    return rs[n - 1]


def round_name(r: dict, lang: str = "en") -> str:
    tr = (r.get("i18n") or {}).get(lang)
    if isinstance(tr, dict):
        return tr.get("name") or r["name"]
    return tr if isinstance(tr, str) and tr else r["name"]


def job_title(v: Vacancy, lang: str = "en") -> str:
    return ((v.i18n or {}).get(lang) or {}).get("title") or v.title


def _criterion_name(c) -> str | None:
    if isinstance(c, dict):
        c = c.get("name") or c.get("criterion") or c.get("label") or c.get("text")
    return str(c).strip()[:120] if c and str(c).strip() else None


def criteria_of(v: Vacancy, n: int) -> list[str]:
    """The round's criteria, then the vacancy's must-haves (knock-out / required questions)."""
    out: list[str] = []
    try:
        r = round_of(v, n)
    except HTTPException:
        r = DEFAULT_ROUND
    items = list(r.get("scorecard") or []) + [q.get("label") or q.get("text") for q in v.questions or []
                                              if isinstance(q, dict) and (q.get("knockout") or q.get("required"))]
    for c in items:
        name = _criterion_name(c)
        if name and name.lower() not in {x.lower() for x in out}:
            out.append(name)
    return out


def interviews_of(db: Session, app: Application) -> list[Interview]:
    return (db.query(Interview).filter(Interview.application_id == app.id).execution_options(skip_scope=True)
            .order_by(Interview.round_no, Interview.id).all())


def next_round(db: Session, app: Application) -> int | None:
    """The first round not yet passed; None when every round is done."""
    rs = rounds_of(app.vacancy)
    done = {i.round_no for i in interviews_of(db, app) if i.status == "done" and i.result != "fail"}
    for n in range(1, len(rs) + 1):
        if n not in done:
            return n
    return None


def scheduled(db: Session, app: Application, round_no: int | None = None) -> Interview | None:
    for i in interviews_of(db, app):
        if i.status == "scheduled" and (round_no is None or i.round_no == round_no):
            return i
    return None


# ─────────────────────────────────────────────── slots

def slot_view(s: InterviewSlot, tz: str, lang: str = "en", names: dict | None = None) -> dict:
    local = to_local(s.starts_at, tz)
    out = {"id": s.id, "vacancy_id": s.vacancy_id, "round_no": s.round_no, "starts_at": iso(s.starts_at),
           "local": local.isoformat(timespec="minutes"), "date": local.date().isoformat(), "time": f"{local:%H:%M}",
           "label": label(local, lang), "timezone": tz, "minutes": s.minutes, "mode": s.mode, "place": s.place,
           "capacity": s.capacity, "booked": s.booked, "left": max(0, s.capacity - s.booked)}
    if names is not None:
        out["interviewer_ids"] = s.interviewer_ids or []
        out["interviewers"] = [{"id": i, "name": names.get(i)} for i in s.interviewer_ids or []]
    return out


def open_slots(db: Session, application: Application, *, now: datetime | None = None,
               lang: str | None = None) -> list[dict]:
    """Times the candidate may book for their next round (Meera and the booking page use this)."""
    app = application
    if app.stage in CLOSED:
        return []
    n = next_round(db, app)
    if n is None:
        return []
    now = now or utcnow()
    tz = vacancy_tz(db, app.vacancy)
    mine = scheduled(db, app, n)
    rows = (db.query(InterviewSlot).filter(InterviewSlot.vacancy_id == app.vacancy_id, InterviewSlot.round_no == n,
                                           InterviewSlot.starts_at > now + _notice(db),
                                           InterviewSlot.booked < InterviewSlot.capacity)
            .execution_options(skip_scope=True).order_by(InterviewSlot.starts_at).limit(200).all())
    lang = lang or app.applicant.language
    busy = _busy_slots(db, rows, round_of(app.vacancy, n), except_id=mine.id if mine else None)
    return [{**slot_view(s, tz, lang), "mine": bool(mine and mine.slot_id == s.id)} for s in rows if s.id not in busy]


def _busy_slots(db: Session, slots, r: dict, except_id: int | None = None) -> set[int]:
    """Slots whose interviewers have another interview then (booking them is refused, so they aren't offered)."""
    if not slots:
        return set()
    lo = min(x.starts_at for x in slots) - timedelta(hours=12)
    hi = max(x.starts_at + timedelta(minutes=x.minutes or 30) for x in slots)
    ivs = (db.query(Interview).filter(Interview.status == "scheduled", Interview.starts_at < hi, Interview.starts_at > lo)
           .execution_options(skip_scope=True).all())
    out = set()
    for x in slots:
        ids = {int(i) for i in (x.interviewer_ids or r.get("interviewer_ids") or [])}
        end = x.starts_at + timedelta(minutes=x.minutes or 30)
        for o in ivs:
            if o.id == except_id or o.slot_id == x.id or o.starts_at >= end:
                continue
            if o.starts_at + timedelta(minutes=o.minutes or 30) <= x.starts_at:
                continue
            if ids & {int(i) for i in o.interviewer_ids or []}:
                out.add(x.id)
                break
    return out


def _days(first: date, last: date):
    if last < first:
        raise field_error("day_to", "The last day is before the first")
    if (last - first).days > 60:
        raise field_error("day_to", "At most 60 days at a time")
    d = first
    while d <= last:
        yield d
        d += timedelta(days=1)


def _off_day(db: Session, v: Vacancy, day: date) -> bool:
    from app.services import attendance_status
    return attendance_status.is_off_day(db, day, v.entity_id, v.location_id)


def _check_people(db: Session, ids: list[int]) -> list[Employee]:
    ids = sorted({int(i) for i in ids or []})
    people = db.query(Employee).filter(Employee.id.in_(ids or [-1])).execution_options(skip_scope=True).all()
    if len(people) != len(ids) or any(not p.is_active for p in people):
        raise field_error("interviewer_ids", "An interviewer was not found or has left")
    return people


def bulk_slots(db: Session, v: Vacancy, *, round_no: int, day: date, day_to: date | None, start: str, end: str,
               minutes: int, capacity: int = 1, interviewer_ids: list[int] | None = None, mode: str | None = None,
               place: str | None = None, gap: int = 0, skip_off_days: bool = True, by: int | None = None,
               now: datetime | None = None) -> list[InterviewSlot]:
    """Slots every `minutes` (+ gap) from `start` to `end` local time on each day; repeats are skipped."""
    r = round_of(v, round_no)
    s_t, e_t = hhmm(start, "from"), hhmm(end, "to")
    if e_t <= s_t:
        raise field_error("to", "The end must be after the start")
    if not 5 <= minutes <= 480:
        raise field_error("minutes", "5 to 480 minutes")
    if not 1 <= capacity <= 500:
        raise field_error("capacity", "1 to 500")
    ids = interviewer_ids if interviewer_ids is not None else r["interviewer_ids"]
    _check_people(db, ids)
    mode = mode or r["mode"]
    if mode not in MODES:
        raise field_error("mode", ", ".join(MODES))
    tz, now = vacancy_tz(db, v), now or utcnow()
    have = {s.starts_at for s in db.query(InterviewSlot).filter(InterviewSlot.vacancy_id == v.id,
                                                                InterviewSlot.round_no == round_no)
            .execution_options(skip_scope=True)}
    made = []
    for d in _days(day, day_to or day):
        if skip_off_days and _off_day(db, v, d):
            continue
        cur, stop = datetime.combine(d, s_t), datetime.combine(d, e_t)
        while cur + timedelta(minutes=minutes) <= stop:
            at = to_utc(cur, tz)
            if at > now and at not in have:
                s = InterviewSlot(vacancy_id=v.id, entity_id=v.entity_id, round_no=round_no, starts_at=at,
                                  minutes=minutes, capacity=capacity, mode=mode, place=place,
                                  interviewer_ids=sorted({int(i) for i in ids or []}))
                db.add(s)
                made.append(s)
                have.add(at)
            cur += timedelta(minutes=minutes + gap)
            if len(made) > 500:
                raise field_error("day_to", "More than 500 slots: pick fewer days or longer slots")
    db.flush()
    from app.services.audit_service import log_action
    log_action(db, "interview_slots_made", performed_by=by, resource_type="vacancy", resource_id=v.id,
               details={"round": round_no, "count": len(made)})
    return made


def _overlaps(a0: datetime, a1: datetime, spans) -> bool:
    return any(a0 < b1 and b0 < a1 for b0, b1 in spans)


def suggest(db: Session, v: Vacancy, *, round_no: int, day: date, day_to: date | None, minutes: int | None = None,
            interviewer_ids: list[int] | None = None, now: datetime | None = None, limit: int = 300) -> list[dict]:
    """Free times shared by all the interviewers: their shift on the day, minus weekly offs, holidays, approved
    leave, interviews already booked and slots already opened."""
    from app.models.leave import LeaveRequest
    from app.services import attendance_status, location_service
    from app.services.shift_service import ShiftResolver
    r = round_of(v, round_no)
    minutes = int(minutes or r["minutes"])
    ids = interviewer_ids if interviewer_ids else r["interviewer_ids"]
    if not ids:
        raise field_error("interviewer_ids", "Pick the interviewers (or set them on the job's round)")
    people = _check_people(db, ids)
    now, vtz = now or utcnow(), vacancy_tz(db, v)
    days = list(_days(day, day_to or day))
    lo, hi = datetime.combine(days[0], time()) - DAY, datetime.combine(days[-1], time()) + 2 * DAY
    busy: dict[int, list] = {p.id: [] for p in people}
    for i in (db.query(Interview).filter(Interview.status == "scheduled", Interview.starts_at >= lo,
                                         Interview.starts_at <= hi).execution_options(skip_scope=True)):
        for e in i.interviewer_ids or []:
            if e in busy:
                busy[e].append((i.starts_at, i.starts_at + timedelta(minutes=i.minutes)))
    for s in (db.query(InterviewSlot).filter(InterviewSlot.starts_at >= lo, InterviewSlot.starts_at <= hi)
              .execution_options(skip_scope=True)):
        for e in s.interviewer_ids or []:
            if e in busy:
                busy[e].append((s.starts_at, s.starts_at + timedelta(minutes=s.minutes)))
    leave = {p.id: [] for p in people}
    for lr in (db.query(LeaveRequest).filter(LeaveRequest.employee_id.in_(list(busy)), LeaveRequest.status == "approved",
                                             LeaveRequest.end_date >= days[0], LeaveRequest.start_date <= days[-1])
               .execution_options(skip_scope=True)):
        leave[lr.employee_id].append(lr)
    res = ShiftResolver(db)
    out = []
    for d in days:
        if attendance_status.is_holiday(db, d, v.location_id):
            continue
        window = None
        for p in people:
            pol = res.policy(p.id, d)
            loc = location_service.location_for(db, p)
            if pol.is_off(d) or attendance_status.is_holiday(db, d, loc.id if loc else None):
                window = None
                break
            etz = location_service.timezone_for(db, p)
            s_local, e_local = datetime.combine(d, pol.start), pol.ends_at(d)
            mid = s_local + (e_local - s_local) / 2
            whole = False
            for lr in leave[p.id]:
                if not lr.start_date <= d <= lr.end_date:
                    continue
                if lr.start_time and lr.end_time:
                    busy[p.id].append((to_utc(datetime.combine(d, lr.start_time), etz),
                                       to_utc(datetime.combine(d, lr.end_time), etz)))
                elif lr.half_day == "first":
                    s_local = max(s_local, mid)
                elif lr.half_day == "second":
                    e_local = min(e_local, mid)
                else:
                    whole = True
            if whole or e_local <= s_local:
                window = None
                break
            w = (to_utc(s_local, etz), to_utc(e_local, etz))
            window = w if window is None else (max(window[0], w[0]), min(window[1], w[1]))
            if window[1] <= window[0]:
                window = None
                break
        if window is None:
            continue
        cur = window[0]
        step = timedelta(minutes=minutes)
        while cur + step <= window[1] and len(out) < limit:
            if cur > now and not any(_overlaps(cur, cur + step, busy[p.id]) for p in people):
                local = to_local(cur, vtz)
                out.append({"starts_at": iso(cur), "local": local.isoformat(timespec="minutes"),
                            "label": label(local), "minutes": minutes, "round_no": round_no,
                            "interviewer_ids": sorted(p.id for p in people)})
            cur += step
    return out


def make_suggested(db: Session, v: Vacancy, picks: list[dict], *, capacity: int = 1, mode: str | None = None,
                   place: str | None = None, by: int | None = None) -> list[InterviewSlot]:
    made = []
    for p in picks:
        at = datetime.fromisoformat(p["starts_at"].rstrip("Z"))
        r = round_of(v, p["round_no"])
        s = InterviewSlot(vacancy_id=v.id, entity_id=v.entity_id, round_no=p["round_no"], starts_at=at,
                          minutes=p["minutes"], capacity=capacity, mode=mode or r["mode"], place=place,
                          interviewer_ids=p["interviewer_ids"])
        db.add(s)
        made.append(s)
    db.flush()
    from app.services.audit_service import log_action
    log_action(db, "interview_slots_made", performed_by=by, resource_type="vacancy", resource_id=v.id,
               details={"suggested": len(made)})
    return made


# ─────────────────────────────────────────────── booking

def _take(db: Session, slot_id: int) -> bool:
    """One seat, re-checked in the UPDATE itself: two bookings at once can't both get the last seat."""
    db.flush()
    res = db.execute(update(InterviewSlot).where(InterviewSlot.id == slot_id,
                                                 InterviewSlot.booked < InterviewSlot.capacity)
                     .values(booked=InterviewSlot.booked + 1).execution_options(synchronize_session=False))
    return res.rowcount == 1


def _free(db: Session, slot_id: int | None) -> None:
    if slot_id:
        db.execute(update(InterviewSlot).where(InterviewSlot.id == slot_id, InterviewSlot.booked > 0)
                   .values(booked=InterviewSlot.booked - 1).execution_options(synchronize_session=False))


def _skip_past_reminders(iv: Interview, now: datetime) -> None:
    left, rem = iv.starts_at - now, {}
    if left <= DAY:
        rem["day"] = "skipped"
    if left <= TWO_H:
        rem["2h"] = "skipped"
    iv.reminders = rem


def _where(iv: Interview, lang: str) -> str:
    if iv.mode == "phone":
        return t(lang, "where_phone")
    if iv.place:
        return t(lang, "where_video" if iv.mode == "video" else "where_in_person", place=iv.place)
    return ""


def notify(db: Session, iv: Interview, key: str, **extra) -> None:
    app = iv.application
    a = app.applicant
    lang = a.language or "en"
    v = app.vacancy
    local = to_local(iv.starts_at, vacancy_tz(db, v))
    r = {**next(iter(rounds_of(v)[iv.round_no - 1:iv.round_no]), {}), "name": iv.round_name}
    text = t(lang, key, name=(a.name or "").split(" ")[0], round=round_name(r, lang), job=job_title(v, lang),
             when=label(local, lang), time=f"{local:%H:%M}", where=_where(iv, lang), **extra).strip()
    rc.tell(db, a, text, application=app)


def check_clash(db: Session, ids, starts_at: datetime, minutes: int | None, *, tz: str | None = None,
                except_id: int | None = None, slot_id: int | None = None) -> None:
    """QA-28: an interviewer can't be in two interviews at once (people booked on one slot share it)."""
    ids = {int(i) for i in ids or []}
    if not ids or starts_at is None:
        return
    end = starts_at + timedelta(minutes=minutes or 30)
    q = (db.query(Interview).filter(Interview.status == "scheduled", Interview.starts_at < end,
                                    Interview.starts_at > starts_at - timedelta(hours=12))
         .execution_options(skip_scope=True))
    for o in q:
        if o.id == except_id or (slot_id and o.slot_id == slot_id):
            continue
        if o.starts_at + timedelta(minutes=o.minutes or 30) <= starts_at:
            continue
        both = ids & {int(i) for i in o.interviewer_ids or []}
        if both:
            who = ", ".join(sorted(names_of(db, both).values())) or "An interviewer"
            at = to_local(o.starts_at, tz) if tz else o.starts_at
            raise HTTPException(409, f"Clash: {who} already has an interview at {at:%d %b %H:%M}")


def _check_when(starts_at: datetime, now: datetime) -> None:
    if starts_at <= now:
        raise field_error("starts_at", "Pick a time in the future")
    if starts_at > now + timedelta(days=366):
        raise field_error("starts_at", "Pick a time within the next year")


def _closed_check(app: Application, lang: str | None = None) -> None:
    if app.stage in CLOSED:
        raise HTTPException(409, t(lang or app.applicant.language, "app_closed"))


def book(db: Session, application: Application, slot_id: int, by: str = "candidate", *, hr_id: int | None = None,
         now: datetime | None = None, send: bool = True, lang: str | None = None, warn: bool = False,
         notice_reason: str | None = None) -> Interview:
    """Book (or move to) a slot. A candidate books their next round; HR any round of the job.
    lang: the language of refusals (else the candidate's). warn: HR inside the notice is asked for a reason."""
    app, now = application, now or utcnow()
    lang = lang or app.applicant.language
    _closed_check(app, lang)
    slot = db.query(InterviewSlot).filter(InterviewSlot.id == slot_id).execution_options(skip_scope=True).first()
    if slot is None or slot.vacancy_id != app.vacancy_id:
        raise field_error("slot_id", t(lang, "slot_gone"), 404)
    if slot.starts_at <= now + (_notice(db) if by != "hr" else timedelta()):
        raise field_error("slot_id", t(lang, "slot_gone"), 409)
    short = check_notice(db, slot.starts_at, now, notice_reason) if by == "hr" and warn else None
    if by != "hr" and slot.round_no != next_round(db, app):
        raise field_error("slot_id", t(lang, "slot_gone"), 409)
    r = round_of(app.vacancy, slot.round_no)
    iv = scheduled(db, app, slot.round_no)
    if iv is not None and iv.slot_id == slot.id:
        return iv
    if iv is not None and by != "hr" and iv.reschedules >= MAX_CANDIDATE_MOVES:
        raise HTTPException(409, t(lang, "book_too_many", n=iv.reschedules))
    try:
        check_clash(db, slot.interviewer_ids or r["interviewer_ids"], slot.starts_at, slot.minutes,
                    tz=vacancy_tz(db, app.vacancy), except_id=iv.id if iv else None, slot_id=slot.id)
    except HTTPException:
        if by != "hr":
            raise field_error("slot_id", t(lang, "slot_full"), 409) from None
        raise
    if not _take(db, slot.id):
        raise field_error("slot_id", t(lang, "slot_full"), 409)
    old_panel = list(iv.interviewer_ids or []) if iv is not None else None
    if iv is not None:
        _free(db, iv.slot_id)
        iv.reschedules = (iv.reschedules or 0) + 1
        iv.confirmed_at = None
        key = "interview_moved"
    else:
        from app.services import recruit_panel
        iv = Interview(application_id=app.id, entity_id=app.entity_id, round_no=slot.round_no, round_name=r["name"],
                       kind=r["kind"], created_by=hr_id,
                       reception_ids=recruit_panel.default_reception(db, app.vacancy.location_id))
        db.add(iv)
        key = "interview_booked"
    iv.slot_id, iv.starts_at, iv.minutes, iv.mode, iv.place = slot.id, slot.starts_at, slot.minutes, slot.mode, slot.place
    iv.interviewer_ids = list(slot.interviewer_ids or r["interviewer_ids"])
    iv.booked_by = (by or "hr")[:10]
    _skip_past_reminders(iv, now)
    db.flush()
    db.refresh(slot)
    if short:
        _log_short_notice(db, iv, short, hr_id)
    _after_booking(db, app, iv, key, hr_id)
    if send:
        notify(db, iv, key)
    _after_panel(db, iv, old_panel, send, hr_id)
    return iv


def _notice(db: Session) -> timedelta:
    from app.services import recruit_panel
    return recruit_panel.notice(db)


def check_notice(db: Session, starts_at: datetime, now: datetime, reason: str | None) -> dict | None:
    """§80 D2: HR inside the minimum notice is warned (409 short_notice); with a reason they go on (logged)."""
    from app.core.errors import AppError
    need = _notice(db)
    if not need or starts_at - now >= need:
        return None
    hours = need.total_seconds() / 3600
    left = max((starts_at - now).total_seconds() / 3600, 0)
    why = " ".join((reason or "").split())[:300]
    if len(why) < 3:
        raise AppError(409, f"This is {left:.0f} hours ahead; the minimum notice is {hours:g} hours. Say why to "
                            "go ahead.", code="short_notice")
    return {"reason": why, "notice_hours": hours, "hours_ahead": round(left, 1)}


def _log_short_notice(db: Session, iv: Interview, short: dict, hr_id: int | None) -> None:
    from app.services.audit_service import log_action
    log_action(db, "interview_short_notice", performed_by=hr_id, resource_type="interview", resource_id=iv.id,
               details={**short, "application": iv.application_id, "at": iso(iv.starts_at)})


def _after_panel(db: Session, iv: Interview, old_panel: list[int] | None, send: bool, hr_id: int | None) -> None:
    """§70: the panel and reception hear of a new time; the candidate is asked to confirm and to fill the form."""
    from app.services import recruit_panel
    if old_panel is not None:
        recruit_panel.on_panel_change(db, iv, old_panel, hr_id)
    recruit_panel.send_pack(db, iv)
    if send:
        recruit_panel.ask_candidate(db, iv)


def _after_booking(db: Session, app: Application, iv: Interview, key: str, hr_id: int | None) -> None:
    if app.stage != "interview":
        rc.move(db, app, "interview", by=hr_id)
    app.applicant.last_activity_at = datetime.utcnow()
    from app.services.audit_service import log_action
    log_action(db, key, performed_by=hr_id, resource_type="interview", resource_id=iv.id,
               details={"application": app.id, "round": iv.round_no, "at": iso(iv.starts_at), "by": iv.booked_by})
    db.commit()


def schedule(db: Session, app: Application, *, round_no: int, starts_at: datetime, minutes: int | None = None,
             mode: str | None = None, place: str | None = None, interviewer_ids: list[int] | None = None,
             hr_id: int | None = None, now: datetime | None = None, send: bool = True,
             reception_ids: list[int] | None = None, warn: bool = False, notice_reason: str | None = None) -> Interview:
    """HR puts an interview at a time of their choosing (no slot)."""
    _closed_check(app)
    now = now or utcnow()
    r = round_of(app.vacancy, round_no)
    if scheduled(db, app, round_no) is not None:
        raise HTTPException(409, "This round is already scheduled: change its time instead")
    _check_when(starts_at, now)
    short = check_notice(db, starts_at, now, notice_reason) if warn else None
    ids = interviewer_ids if interviewer_ids is not None else r["interviewer_ids"]
    _check_people(db, ids)
    check_clash(db, ids, starts_at, minutes or r["minutes"], tz=vacancy_tz(db, app.vacancy))
    iv = Interview(application_id=app.id, entity_id=app.entity_id, round_no=round_no, round_name=r["name"],
                   kind=r["kind"], mode=mode or r["mode"], starts_at=starts_at, minutes=minutes or r["minutes"],
                   place=place, interviewer_ids=sorted({int(i) for i in ids}), booked_by="hr", created_by=hr_id)
    if iv.mode not in MODES:
        raise field_error("mode", ", ".join(MODES))
    from app.services import recruit_panel
    recruit_panel.set_reception(db, iv, recruit_panel.default_reception(db, app.vacancy.location_id)
                                if reception_ids is None else reception_ids)
    _skip_past_reminders(iv, now)
    db.add(iv)
    db.flush()
    if short:
        _log_short_notice(db, iv, short, hr_id)
    _after_booking(db, app, iv, "interview_booked", hr_id)
    if send:
        notify(db, iv, "interview_booked")
    _after_panel(db, iv, None, send, hr_id)
    return iv


def reschedule(db: Session, iv: Interview, *, starts_at: datetime | None = None, slot_id: int | None = None,
               minutes: int | None = None, mode: str | None = None, place: str | None = None,
               interviewer_ids: list[int] | None = None, hr_id: int | None = None, now: datetime | None = None,
               send: bool = True, reception_ids: list[int] | None = None, warn: bool = False,
               notice_reason: str | None = None) -> Interview:
    """A new time (counted as a reschedule) and / or other details."""
    if iv.status != "scheduled":
        raise HTTPException(409, f"This interview is {iv.status}")
    now = now or utcnow()
    if slot_id is not None:
        slot = db.query(InterviewSlot).filter(InterviewSlot.id == slot_id).execution_options(skip_scope=True).first()
        if slot is not None and slot.round_no != iv.round_no:
            raise field_error("slot_id", "That time is for another round")
        iv = book(db, iv.application, slot_id, by="hr", hr_id=hr_id, now=now, send=send, warn=warn,
                  notice_reason=notice_reason)
        if reception_ids is not None:                                   # §70: reception on an open time too
            from app.services import recruit_panel
            recruit_panel.set_reception(db, iv, reception_ids)
            db.commit()
        return iv
    moved = False
    new_at = starts_at if starts_at is not None and starts_at != iv.starts_at else None
    short = None
    if new_at is not None:
        _check_when(new_at, now)
        short = check_notice(db, new_at, now, notice_reason) if warn else None
    if new_at is not None or minutes or interviewer_ids is not None:
        check_clash(db, interviewer_ids if interviewer_ids is not None else iv.interviewer_ids, new_at or iv.starts_at,
                    minutes or iv.minutes, tz=vacancy_tz(db, iv.application.vacancy), except_id=iv.id,
                    slot_id=None if new_at is not None else iv.slot_id)
    old_panel = list(iv.interviewer_ids or [])
    if new_at is not None:
        _free(db, iv.slot_id)
        iv.slot_id, iv.starts_at, moved = None, starts_at, True
        iv.reschedules = (iv.reschedules or 0) + 1
        iv.confirmed_at = None
        _skip_past_reminders(iv, now)
    if minutes:
        iv.minutes = minutes
    if mode:
        if mode not in MODES:
            raise field_error("mode", ", ".join(MODES))
        iv.mode = mode
    if place is not None:
        iv.place = place or None
    if interviewer_ids is not None:
        _check_people(db, interviewer_ids)
        iv.interviewer_ids = sorted({int(i) for i in interviewer_ids})
    from app.services import recruit_panel
    if reception_ids is not None:
        recruit_panel.set_reception(db, iv, reception_ids)
    from app.services.audit_service import log_action
    log_action(db, "interview_changed", performed_by=hr_id, resource_type="interview", resource_id=iv.id,
               details={"moved": moved, "at": iso(iv.starts_at)})
    if short:
        _log_short_notice(db, iv, short, hr_id)
    db.commit()
    if moved and send:
        notify(db, iv, "interview_moved")
    recruit_panel.on_panel_change(db, iv, old_panel, hr_id)          # §70: signatures and the pack follow the panel
    if moved:
        recruit_panel.send_pack(db, iv)
        if send:
            recruit_panel.ask_candidate(db, iv)
    return iv


def cancel(db: Session, iv: Interview, *, by: str = "hr", hr_id: int | None = None, reason: str | None = None,
           send: bool = True) -> Interview:
    if iv.status != "scheduled":
        raise HTTPException(409, f"This interview is {iv.status}")
    iv.status = "cancelled"
    _free(db, iv.slot_id)
    rc.add_message(db, iv.application.applicant, f"Interview {iv.round_name} cancelled by {by}"
                   + (f" ({reason})" if reason else ""), "system", application=iv.application, hr_id=hr_id)
    from app.services.audit_service import log_action
    log_action(db, "interview_cancelled", performed_by=hr_id, resource_type="interview", resource_id=iv.id,
               details={"by": by, "reason": reason})
    db.commit()
    if send:
        notify(db, iv, "interview_cancelled")
    from app.services import recruit_panel
    recruit_panel.on_cancel(db, iv)                                  # §70: the panel and reception
    return iv


def set_status(db: Session, iv: Interview, status: str, *, result: str | None = None, reason: str | None = None,
               hr_id: int | None = None, send: bool = True) -> Interview:
    if status == "cancelled":
        return cancel(db, iv, hr_id=hr_id, reason=reason, send=send)
    if status not in ("done", "no_show"):
        raise field_error("status", "done, no_show or cancelled")
    if result is not None and result not in ("pass", "fail", "hold"):
        raise field_error("result", "pass, fail or hold")
    if iv.status == "cancelled":
        raise HTTPException(409, "This interview was cancelled")
    if iv.starts_at and iv.starts_at > utcnow():
        raise HTTPException(409, "This interview hasn't started yet: mark it after its start time")
    iv.status, iv.result = status, (result if status == "done" else None)
    rc.add_message(db, iv.application.applicant, f"Interview {iv.round_name}: {status.replace('_', ' ')}"
                   + (f" ({result})" if iv.result else ""), "system", application=iv.application, hr_id=hr_id)
    from app.services.audit_service import log_action
    log_action(db, "interview_status", performed_by=hr_id, resource_type="interview", resource_id=iv.id,
               details={"status": status, "result": iv.result})
    db.commit()
    return iv


def invite(db: Session, app: Application, *, hr_id: int | None = None, now: datetime | None = None) -> dict:
    """A booking link for the next round, sent with tell."""
    _closed_check(app)
    n = next_round(db, app)
    if n is None:
        raise HTTPException(409, "Every round is done for this application")
    slots = open_slots(db, app, now=now)
    if not slots:
        raise HTTPException(409, "Open some interview times for this round first")
    a = app.applicant
    raw = rc.new_link(db, a, "book", application=app)
    url = rc.public_url(f"/interview/{raw}")
    r = round_of(app.vacancy, n)
    lang = a.language or "en"
    db.commit()
    rc.tell(db, a, t(lang, "interview_invite", name=(a.name or "").split(" ")[0], round=round_name(r, lang),
                     job=job_title(app.vacancy, lang), link=url), application=app, hr_id=hr_id)
    db.commit()
    return {"link": url, "round_no": n, "open_slots": len(slots)}


# ─────────────────────────────────────────────── scheduler

def send_reminders(db: Session, now: datetime | None = None) -> int:
    """Day before and 2 h before, once each (Interview.reminders keeps what went)."""
    now = now or utcnow()
    sent = 0
    rows = (db.query(Interview).filter(Interview.status == "scheduled", Interview.starts_at > now,
                                       Interview.starts_at <= now + DAY)
            .execution_options(skip_scope=True).order_by(Interview.starts_at).all())
    for iv in rows:
        if iv.application is None or iv.application.stage in CLOSED or iv.application.applicant.erased_at:
            continue
        rem = dict(iv.reminders or {})
        key = None
        if iv.starts_at - now <= TWO_H:
            if "2h" not in rem:
                key, rem["2h"] = "interview_reminder_2h", now.isoformat()
                rem.setdefault("day", "skipped")
        elif "day" not in rem:
            key, rem["day"] = "interview_reminder_day", now.isoformat()
        if key is None:
            continue
        iv.reminders = rem
        db.commit()
        notify(db, iv, key)
        sent += 1
    db.commit()
    return sent


def drive_end(db: Session, d: WalkInDrive) -> datetime:
    """The end of the drive's day at its site, in UTC."""
    return to_utc(datetime.combine(d.day + timedelta(days=1), time()), tz_of(db, d.location_id, d.entity_id))


def close_drives(db: Session, now: datetime | None = None) -> dict:
    """At the end of a drive's day: tokens never checked in are no-shows; the drive is done."""
    now = now or utcnow()
    out = {"drives": 0, "no_shows": 0}
    for d in (db.query(WalkInDrive).filter(WalkInDrive.status.in_(("planned", "running")),
                                           WalkInDrive.day <= (now + DAY).date())
              .execution_options(skip_scope=True)):
        if now < drive_end(db, d):
            continue
        for tok in db.query(DriveToken).filter(DriveToken.drive_id == d.id, DriveToken.status == "issued"):
            tok.status = "no_show"
            out["no_shows"] += 1
        d.status = "done"
        out["drives"] += 1
    db.commit()
    return out


def run(db: Session, now: datetime | None = None) -> dict:
    from app.services import recruit_channels, recruit_panel, recruit_regret
    follow = recruit_panel.follow_ups(db, now)                       # §80 D2: before the day-before reminder
    out = {"reminders": send_reminders(db, now), **close_drives(db, now), **follow}
    out.update(recruit_channels.close_due_posts(db))                # §70: posts past their run or closing date
    from app.services import recruit_campaigns                       # §78 K: campaigns start and end by date
    out.update(recruit_campaigns.run_due(db))
    out["regrets"] = recruit_regret.send_due(db)                     # §70: queued regret letters
    return out


# ─────────────────────────────────────────────── scorecards

def is_hr(user: Employee) -> bool:
    return user.role == "admin"


def may_score(user: Employee, iv: Interview) -> bool:
    return user.id in [int(i) for i in iv.interviewer_ids or []] or is_hr(user)


def card_view(sc: Scorecard | None, names: dict | None = None) -> dict | None:
    if sc is None:
        return None
    return {"id": sc.id, "interviewer_id": sc.interviewer_id,
            "interviewer": (names or {}).get(sc.interviewer_id), "ratings": sc.ratings or [], "overall": sc.overall,
            "recommendation": sc.recommendation, "note": sc.note, "submitted_at": iso(sc.submitted_at)}


def may_read_cards(user: Employee, iv: Interview) -> bool:
    """HR and the job's hiring manager read the submitted scorecards (read-only for the manager)."""
    from sqlalchemy.orm import object_session

    from app.services.recruit_applicants import is_acting_manager
    return is_hr(user) or is_acting_manager(object_session(iv), user, iv.application.vacancy)


def visible_cards(db: Session, iv: Interview, user: Employee) -> list[dict]:
    names = names_of(db, [s.interviewer_id for s in iv.scorecards])
    return [card_view(s, names) for s in sorted(iv.scorecards, key=lambda s: s.interviewer_id)
            if s.submitted_at or s.interviewer_id == user.id]


def my_card(db: Session, iv: Interview, user: Employee) -> Scorecard | None:
    return db.query(Scorecard).filter(Scorecard.interview_id == iv.id, Scorecard.interviewer_id == user.id).first()


def save_scorecard(db: Session, iv: Interview, user: Employee, *, ratings: list[dict], overall: int | None,
                   recommendation: str | None, note: str | None, submit: bool) -> Scorecard:
    if not may_score(user, iv):
        raise HTTPException(403, "Only the interviewers on this interview (or HR) fill its scorecard")
    if iv.status == "cancelled":
        raise HTTPException(409, "This interview was cancelled")
    if iv.starts_at and iv.starts_at > utcnow():
        raise HTTPException(409, "The scorecard opens when the interview starts")
    mine = my_card(db, iv, user)
    if mine is not None and mine.submitted_at is not None:
        raise HTTPException(409, "This scorecard was submitted and can't be changed")
    allowed = {c.lower(): c for c in criteria_of(iv.application.vacancy, iv.round_no)}
    clean = []
    for i, r in enumerate(ratings or []):
        name = _criterion_name(r.get("criterion"))
        if not name or (allowed and name.lower() not in allowed):
            raise field_error(f"ratings.{i}.criterion", "Not a criterion of this round")
        score = r.get("score")
        if score is not None and (not isinstance(score, int) or not 1 <= score <= 5):
            raise field_error(f"ratings.{i}.score", "1 to 5")
        clean.append({"criterion": allowed.get(name.lower(), name), "score": score,
                      "note": (r.get("note") or "")[:500] or None})
    if overall is not None and not 1 <= overall <= 5:
        raise field_error("overall", "1 to 5")
    choices = rc.hire_choices(db)                                   # §80 D3: yes / no, or the four levels
    if recommendation is not None and recommendation not in choices:
        raise field_error("recommendation", ", ".join(choices))
    if submit and (overall is None or recommendation is None):
        raise field_error("overall" if overall is None else "recommendation", "Needed to submit")
    sc = mine
    if sc is None:
        sc = Scorecard(interview_id=iv.id, interviewer_id=user.id)
        db.add(sc)
    sc.ratings, sc.overall, sc.recommendation, sc.note = clean, overall, recommendation, (note or None)
    if submit and sc.submitted_at is None:
        sc.submitted_at = datetime.utcnow()
    from app.services.audit_service import log_action
    db.flush()
    log_action(db, "scorecard_saved", performed_by=user.id, resource_type="interview", resource_id=iv.id,
               details={"submitted": bool(sc.submitted_at)})
    db.commit()
    return sc


def names_of(db: Session, ids) -> dict:
    ids = {int(i) for i in ids if i}
    if not ids:
        return {}
    return {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_(ids)).execution_options(skip_scope=True)}


def panel(db: Session, app: Application) -> dict:
    """Every round's scorecards side by side: a criteria x (round, interviewer) table with averages."""
    ivs = [i for i in interviews_of(db, app) if i.status != "cancelled"]
    ids = {x for i in ivs for x in (i.interviewer_ids or [])} | {s.interviewer_id for i in ivs for s in i.scorecards}
    names = names_of(db, ids)
    tz = vacancy_tz(db, app.vacancy)
    rounds, columns, criteria, recs, missing, overalls = [], [], [], {r: 0 for r in RECOMMENDATIONS}, [], []
    cells: dict[str, dict[str, int]] = {}
    for i in ivs:
        cards = sorted(i.scorecards, key=lambda s: s.interviewer_id)
        rounds.append({"interview_id": i.id, "round_no": i.round_no, "round_name": i.round_name, "kind": i.kind,
                       "status": i.status, "result": i.result, "starts_at": iso(i.starts_at),
                       **stamp(i.starts_at, tz), "minutes": i.minutes,
                       "interviewers": [{"id": x, "name": names.get(x)} for x in i.interviewer_ids or []],
                       "criteria": criteria_of(app.vacancy, i.round_no),
                       "scorecards": [card_view(s, names) for s in cards]})
        for c in criteria_of(app.vacancy, i.round_no):
            if c.lower() not in {x.lower() for x in criteria}:
                criteria.append(c)
        have = {s.interviewer_id for s in cards if s.submitted_at}
        from app.services import recruit_panel
        rounds[-1]["sheet"] = recruit_panel.sheet_summary(db, i)            # §70: the joint rating sheet
        if i.status == "done" and rounds[-1]["sheet"] is None:
            missing += [{"interview_id": i.id, "interviewer_id": x, "interviewer": names.get(x)}
                        for x in i.interviewer_ids or [] if x not in have]
        for s in cards:
            key = f"{i.id}:{s.interviewer_id}"
            columns.append({"key": key, "interview_id": i.id, "round_name": i.round_name,
                            "interviewer": names.get(s.interviewer_id), "overall": s.overall,
                            "recommendation": s.recommendation, "submitted": bool(s.submitted_at)})
            if s.overall:
                overalls.append(s.overall)
            if s.recommendation in recs:
                recs[s.recommendation] += 1
            for r in s.ratings or []:
                if r.get("score"):
                    cells.setdefault(r["criterion"].lower(), {})[key] = r["score"]
                    if r["criterion"].lower() not in {x.lower() for x in criteria}:
                        criteria.append(r["criterion"])
    matrix = []
    for c in criteria:
        row = cells.get(c.lower(), {})
        matrix.append({"criterion": c, "scores": row,
                       "average": round(sum(row.values()) / len(row), 2) if row else None})
    a, v = app.applicant, app.vacancy
    return {"application": {"id": app.id, "stage": app.stage, "score": app.score, "candidate_id": app.candidate_id,
                            "reserve_rank": app.reserve_rank, "has_phone": bool(app.applicant.phone),
                            "applicant": {"id": a.id, "name": a.name},
                            "vacancy": {"id": v.id, "code": v.code, "title": v.title}},
            "rounds": rounds, "columns": columns, "matrix": matrix,
            "overall_average": round(sum(overalls) / len(overalls), 2) if overalls else None,
            "recommendations": recs, "missing": missing}


# ─────────────────────────────────────────────── walk-in drives

def drive_view(db: Session, d: WalkInDrive) -> dict:
    counts = dict(db.query(DriveToken.status, func.count(DriveToken.id)).filter(DriveToken.drive_id == d.id)
                  .group_by(DriveToken.status).all())
    loc = db.query(Location).filter(Location.id == d.location_id).execution_options(skip_scope=True).first()
    vs = (db.query(Vacancy).filter(Vacancy.id.in_(d.vacancy_ids or [-1])).execution_options(skip_scope=True)
          .order_by(Vacancy.id).all())
    return {"id": d.id, "entity_id": d.entity_id, "location_id": d.location_id, "location": loc.name if loc else None,
            "timezone": tz_of(db, d.location_id, d.entity_id),
            "title": d.title, "vacancy_ids": d.vacancy_ids or [],
            "vacancies": [{"id": v.id, "code": v.code, "title": v.title} for v in vs],
            "day": d.day.isoformat(), "starts": d.starts,
            "ends": d.ends, "capacity": d.capacity, "venue": d.venue, "status": d.status,
            "tokens": sum(counts.values()), "counts": {s: counts.get(s, 0) for s in TOKEN_STATUSES}}


def token_url(code: str) -> str:
    return rc.public_url(f"/interview/token/{code}")


def issue_token(db: Session, d: WalkInDrive, a: Applicant, app: Application | None = None, *,
                send: bool = True, by: int | None = None) -> DriveToken:
    """The next number of this drive, and a random code for the QR; one token per person and drive."""
    if d.status in ("done", "cancelled"):
        raise HTTPException(409, f"This drive is {d.status}")
    old = db.query(DriveToken).filter(DriveToken.drive_id == d.id, DriveToken.applicant_id == a.id).first()
    if old is not None:
        if app is not None and old.application_id is None:
            old.application_id = app.id
            db.commit()
        return old
    if db.query(func.count(DriveToken.id)).filter(DriveToken.drive_id == d.id).scalar() >= d.capacity:
        raise HTTPException(409, f"The drive is full ({d.capacity} tokens)")
    tok = None
    for _ in range(5):
        n = (db.query(func.max(DriveToken.number)).filter(DriveToken.drive_id == d.id).scalar() or 0) + 1
        try:
            with db.begin_nested():
                tok = DriveToken(drive_id=d.id, applicant_id=a.id, application_id=app.id if app else None, number=n,
                                 code=secrets.token_urlsafe(12))
                db.add(tok)
            break
        except IntegrityError:
            tok = None
    if tok is None:
        raise HTTPException(409, "Could not give a token now; try again")
    from app.services.audit_service import log_action
    log_action(db, "drive_token", performed_by=by, resource_type="walkin_drive", resource_id=d.id,
               details={"number": tok.number, "applicant": a.id})
    db.commit()
    if send and a.phone:
        lang = a.language or "en"
        rc.tell(db, a, t(lang, "drive_token", name=(a.name or "").split(" ")[0], drive=d.title,
                         date=day_label(d.day, lang),
                         time=d.starts, number=tok.number, link=token_url(tok.code)), application=app, hr_id=by)
        db.commit()
    return tok


def token_view(db: Session, tok: DriveToken, with_person: bool = True, tz: str | None = None) -> dict:
    if tz is None:
        d = db.query(WalkInDrive).filter(WalkInDrive.id == tok.drive_id).execution_options(skip_scope=True).first()
        tz = tz_of(db, d.location_id, d.entity_id) if d else tz_of(db)
    out = {"id": tok.id, "drive_id": tok.drive_id, "number": tok.number, "status": tok.status,
           "checked_in_at": iso(tok.checked_in_at), **stamp(tok.checked_in_at, tz, "checked_in_"),
           "test_marks": tok.test_marks, "application_id": tok.application_id}
    if with_person:
        a = db.query(Applicant).filter(Applicant.id == tok.applicant_id).execution_options(skip_scope=True).first()
        app = (db.query(Application).filter(Application.id == tok.application_id).execution_options(skip_scope=True)
               .first() if tok.application_id else None)
        out.update({"applicant_id": tok.applicant_id, "name": a.name if a else None,
                    "stage": app.stage if app else None, "vacancy": app.vacancy.title if app else None,
                    "code": tok.code, "link": token_url(tok.code)})
    return out


def checkin(db: Session, d: WalkInDrive, code: str, *, by: int | None = None) -> dict:
    tok = db.query(DriveToken).filter(DriveToken.code == (code or "").strip()).first()
    if tok is None:
        raise field_error("code", "No token has this code", 404)
    if tok.drive_id != d.id:
        raise field_error("code", "This token is for another drive", 409)
    if d.status in ("done", "cancelled"):
        raise HTTPException(409, f"This drive is {d.status}")
    already = tok.status != "issued"
    if not already:
        _mark_in(tok, d)
        from app.services.audit_service import log_action
        log_action(db, "drive_checkin", performed_by=by, resource_type="walkin_drive", resource_id=d.id,
                   details={"number": tok.number})
        db.commit()
    return {**token_view(db, tok), "already": already}


def _mark_in(tok: DriveToken, d: WalkInDrive) -> None:
    tok.status = "checked_in"
    tok.checked_in_at = tok.checked_in_at or datetime.utcnow()
    if d.status == "planned":
        d.status = "running"


def update_token(db: Session, tok: DriveToken, d: WalkInDrive, *, status: str | None = None,
                 marks: dict | None = None, by: int | None = None) -> DriveToken:
    """HR at the gate / test table: status, trade-test marks (marks alone move a waiting token to tested)."""
    if marks is not None:
        if len(str(marks)) > 4000:
            raise field_error("test_marks", "Too long")
        for k, val in marks.items():
            if isinstance(val, (int, float)) and not isinstance(val, bool) and not 0 <= val <= 1000:
                raise field_error("test_marks", f"{k}: 0 to 1000")
        tok.test_marks = marks
        if status is None and tok.status in ("issued", "checked_in"):
            _mark_in(tok, d)
            tok.status = "tested"
    if status == "checked_in":
        _mark_in(tok, d)
    elif status is not None:
        if status in ("tested", "done") and tok.checked_in_at is None:
            _mark_in(tok, d)
        tok.status = status
    from app.services.audit_service import log_action
    log_action(db, "drive_token_changed", performed_by=by, resource_type="drive_token", resource_id=tok.id,
               details={"status": tok.status, "marks": bool(tok.test_marks)})
    db.commit()
    return tok


def queue(db: Session, d: WalkInDrive) -> dict:
    toks = db.query(DriveToken).filter(DriveToken.drive_id == d.id).order_by(DriveToken.number).all()
    tz = tz_of(db, d.location_id, d.entity_id)
    items = [token_view(db, x, tz=tz) for x in toks]
    waiting = [x for x in items if x["status"] == "checked_in"]
    return {"drive": drive_view(db, d), "items": items, "waiting": len(waiting),
            "next": waiting[0]["number"] if waiting else None}


# ─────────────────────────────────────────────── the decision

def candidate_source(db: Session, app: Application) -> str:
    src = app.source or app.applicant.source
    if src in ("referral", "agency", "walk_in"):
        return src
    if src == "qr" or db.query(DriveToken.id).filter(DriveToken.application_id == app.id).first():
        return "walk_in"
    if src in ("other",):
        return "other"
    return "portal"


def _band_check(v: Vacancy, d: dict) -> tuple[str, str] | None:
    """("above" or "below", the text): the offered pay against the vacancy's band, in the vacancy's pay basis."""
    low, high = v.pay_min, v.pay_max or v.pay_target
    if not (low or high):
        return None
    basis, monthly, rate = d.get("pay_basis"), d.get("monthly_salary"), d.get("pay_rate")
    if v.pay_basis == "daily":
        amount = rate if basis == "daily" else (monthly / 26 if monthly else None)
    elif v.pay_basis == "ctc_year":
        amount = d.get("ctc_annual") or (monthly * 12 if monthly else (rate * 26 * 12 if rate else None))
    else:
        amount = monthly if monthly else (rate * 26 if rate and basis == "daily" else None)
    if not amount:
        return None
    per = {"daily": "a day", "ctc_year": "a year (CTC)"}.get(v.pay_basis, "a month")
    band = f"{rc.money(low, v.currency) or '…'} to {rc.money(high, v.currency) or '…'} {per}"
    same = v.pay_basis == basis or (v.pay_basis == "ctc_year" and d.get("ctc_annual"))
    shown = f"{'' if same else 'about '}{rc.money(amount, v.currency)} {per}"
    if high and amount > high:
        return "above", (f"The pay ({shown}) is above this job's band ({band}): an authorised signatory other "
                         "than the person who makes the offer must sign it.")
    if low and amount < low:
        return "below", f"The pay ({shown}) is below this job's band ({band})."
    return None


def band_warning(v: Vacancy, d: dict) -> str | None:
    """The warning shown at selection, above or below the band."""
    got = _band_check(v, d)
    return got[1] if got else None


def above_band(v: Vacancy, d: dict) -> str | None:
    """The warning when the pay is above the band: the offer then needs a signatory other than its maker."""
    got = _band_check(v, d)
    return got[1] if got and got[0] == "above" else None


def openings_taken(db: Session, v: Vacancy) -> int:
    """Joiners made from this vacancy, less the dropped ones."""
    from app.models.candidate import Candidate
    return (db.query(func.count(Application.id)).join(Candidate, Candidate.id == Application.candidate_id)
            .filter(Application.vacancy_id == v.id, Candidate.status != "dropped")
            .execution_options(skip_scope=True).scalar() or 0)


def select(db: Session, app: Application, data: dict, user: Employee) -> tuple:
    """The existing Candidate (offer flow), with the same checks as adding a joiner by hand.
    Returns (candidate, duplicates, vacancy filled, band warning or None)."""
    from app.models.candidate import Candidate
    from app.models.department import Department
    from app.routers import candidates as cr
    from app.services import candidates as csvc
    from app.services.audit_service import log_action
    if app.candidate_id:
        raise HTTPException(409, "Already selected: open the joiner to make the offer")
    if app.stage in ("rejected", "withdrawn"):
        raise HTTPException(409, f"This application is {app.stage}")
    a, v = app.applicant, app.vacancy
    if v.status in ("closed", "filled"):
        raise HTTPException(409, f"This vacancy is {v.status}: reopen it (and raise its openings) first")
    if openings_taken(db, v) >= (v.openings or 1):
        raise HTTPException(409, f"All {v.openings or 1} openings of this vacancy are taken: raise its openings first")
    if not a.phone:
        raise field_error("phone", "The applicant has no phone number: add it first")
    emp_type = data.get("employment_type") or (v.employment_type if v.employment_type in cr.EMPLOYMENT else "full_time")
    dept = data.get("department")
    if not dept and v.department_id:
        d = db.get(Department, v.department_id)
        dept = d.name if d else None
    source = candidate_source(db, app)
    referrer = None
    if a.referrer_id:
        e = db.get(Employee, a.referrer_id)
        referrer = e.id if e is not None and e.is_active else None
        source = "referral" if source in ("portal", "other") or app.source == "referral" else source
    manager = data.get("reporting_manager_id")
    if manager is None and v.hiring_manager_id:
        e = db.get(Employee, v.hiring_manager_id)
        manager = e.id if e is not None and e.is_active else None
    d = {"name": a.name, "phone": a.phone, "email": a.email, "location_id": data.get("location_id") or v.location_id,
         "department": dept, "designation": data.get("designation") or v.designation,
         "reporting_manager_id": manager, "shift_id": data.get("shift_id") or v.shift_id, "line_id": None,
         "employment_type": emp_type, "pay_basis": data.get("pay_basis") or "monthly",
         "grade_id": data.get("grade_id") or v.grade_id,          # Phase 5: rules by grade
         "monthly_salary": data.get("monthly_salary"), "pay_rate": data.get("pay_rate"),
         "salary_structure_id": data.get("salary_structure_id"), "ctc_annual": data.get("ctc_annual"),
         "joining_date": data["joining_date"], "source": source,
         "referred_by_id": referrer if source == "referral" else None,
         "agency_id": a.agency_id if source == "agency" else None,
         "rejoin_of_id": data.get("rejoin_of_id") or a.former_employee_id,
         "language": a.language if a.language in LANGS else "en", "notes": data.get("notes"),
         "internship_track": data.get("internship_track"), "internship_end": data.get("internship_end"),
         "mentor_id": data.get("mentor_id"), "college": None}
    cr._ctc_terms(db, d, d["monthly_salary"], d["ctc_annual"])
    cr._check_pay(d["pay_basis"], d["monthly_salary"], d["pay_rate"], emp_type)
    cr._check_intern(emp_type, d["joining_date"], d["internship_end"], d["internship_track"])
    cr._check_refs(db, d)
    cr._check_joining(db, d["location_id"], d["joining_date"])          # 37 B7
    d.update(cr._intern_fields(d, emp_type))
    d["phone"] = csvc.phone_e164(db, d["location_id"], a.phone)
    d["email"] = (a.email or "").lower() or None
    dup = cr._refuse_duplicates(db, d["phone"], d["email"], same_person_id=d["rejoin_of_id"])
    warning = band_warning(v, d)
    c = Candidate(**d, created_by=user.id)
    db.add(c)
    db.flush()
    app.candidate_id = c.id
    rc.move(db, app, "selected", by=user.id)
    a.last_activity_at = datetime.utcnow()
    filled = False
    db.flush()
    if openings_taken(db, v) >= (v.openings or 1) and v.status in ("draft", "open", "paused"):   # §70: not the dropped
        v.status, filled = "filled", True
        if v.requisition is not None and v.requisition.status == "approved":
            v.requisition.status = "filled"
        from app.services import recruit_channels
        recruit_channels.close_vacancy_posts(db, v)       # filled: its posts close, as on a status change
    log_action(db, "candidate_added", user.id, {"name": c.name, "designation": c.designation, "application": app.id},
               resource_type="candidate", resource_id=c.id)
    log_action(db, "application_selected", user.id, {"candidate": c.id, "vacancy_filled": filled,
                                                     "band_warning": bool(warning)},
               resource_type="application", resource_id=app.id)
    db.commit()
    db.refresh(c)
    if data.get("tell"):
        lang = a.language or "en"
        rc.tell(db, a, t(lang, "selected", name=(a.name or "").split(" ")[0], job=job_title(v, lang)),
                application=app, hr_id=user.id)
        app.told_at = datetime.utcnow()
        db.commit()
    return c, dup, filled, warning


def reserve(db: Session, app: Application, rank: int | None, user: Employee) -> Application:
    """§70: the 2nd / 3rd choice for this vacancy, offered the job when the 1st declines (one per rank)."""
    from app.services.audit_service import log_action
    if rank not in (None, 2, 3):
        raise field_error("rank", "2nd or 3rd choice")
    if app.candidate_id or app.stage in CLOSED:
        raise HTTPException(409, f"This application is {app.stage}: it can't be a ranked choice")
    if rank is not None:
        other = (db.query(Application).filter(Application.vacancy_id == app.vacancy_id, Application.reserve_rank == rank,
                                              Application.id != app.id).first())
        if other is not None:
            raise HTTPException(409, f"{other.applicant.name} is already the {'2nd' if rank == 2 else '3rd'} choice")
    app.reserve_rank = rank
    log_action(db, "application_reserved", user.id, {"rank": rank}, resource_type="application", resource_id=app.id)
    db.commit()
    return app


def reject(db: Session, app: Application, *, reason: str, tell: bool, user: Employee,
           reason_code: str | None = None) -> Application:
    if app.stage == "rejected":
        raise HTTPException(409, "Already rejected")
    if app.candidate_id:
        raise HTTPException(409, "Already selected: drop the joiner instead")
    for iv in interviews_of(db, app):
        if iv.status == "scheduled":
            iv.status = "cancelled"
            _free(db, iv.slot_id)
    rc.move(db, app, "rejected", by=user.id, reason=reason or None, reason_code=reason_code)
    a, v = app.applicant, app.vacancy
    rc.set_retention(db, a)
    db.commit()
    if tell:                                             # §70: the regret letter (once), with the polite text
        from app.services import recruit_regret
        recruit_regret.send(db, app, user)
    return app
