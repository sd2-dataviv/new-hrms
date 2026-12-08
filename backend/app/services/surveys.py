"""
Phase 16 A: surveys and eNPS.

  templates       ready-made: a 5-question pulse, an eNPS (the 0-10 question and "why"), a 20-question engagement
                  survey; every question in English, Hindi and Arabic
  save_survey     HR builds one (draft): title, questions (rating 1-5 / eNPS 0-10 / single / multiple choice / text,
                  required or not, in en / hi / ar), the audience (entity / site / department / worker type; active
                  people only), when it opens and closes, the repeat (monthly / quarterly), anonymous (on by default),
                  WhatsApp links (off unless ticked)
  open_survey     invites the audience (told in the app; on WhatsApp only when ticked, and only if they opted in).
                  An opening day in the future: "scheduled", opened by the daily job
  respond         a person answers once, in their language; the required questions checked. No edits after
  results         the response rate, each question's spread, the eNPS (% of 9-10 minus % of 0-6) and its trend over
                  the rounds, each question by department / site / worker type, the comments. ANONYMOUS SURVEYS: the
                  whole survey, any group and any value from fewer than 5 answers is hidden ("Fewer than 5 answers");
                  if the hidden groups of a breakdown add up to fewer than 5 the next smallest is hidden too (so a
                  hidden group can't be worked out by subtraction); comments are listed without names, only from 5
                  answers. Nobody (HR included) sees who wrote what. A NAMED survey (it says so at the top) shows HR
                  each person's answers
  ai_summary      the comments to the Ollama model: themes and tone, which HR edits and saves (save_summary)
  share           a short results post to the feed (16 B; tolerated when it isn't there)
  export          Excel, with the same rule of at least 5
  run_daily       closes surveys after their last day (and opens the next round of a repeating one), opens the
                  scheduled ones, reminds those who haven't answered after 3 days and the day before it closes
                  (each once: approval_reminders)
  inbox_items / my_open_count   the person's surveys to answer (the Inbox and the dashboard card)

How anonymity is kept is in app/models/survey.py. Scoped HR (an HR head limited to some entities): the invites have an
employee_id so org_scope limits them by itself; the responses have none, so they are limited here by the entity_id kept
on each response (results, comments, the export and the AI summary all go through _responses / _answers). The audience
of a survey a scoped HR head opens is their own people (the Employee query is scoped too).
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.langs import LANGS as ALL_LANGS
from app.models.employee import Employee
from app.models.survey import (LANGS, MIN_GROUP, QUESTION_KINDS, REPEATS, SURVEY_KINDS, WORKER_TYPES, Survey, SurveyAnswer,
                               SurveyInvite, SurveyQuestion, SurveyResponse)

log = logging.getLogger(__name__)

HIDDEN = "Fewer than 5 answers"
REMIND_AFTER_DAYS = 3
MAX_QUESTIONS = 60
MAX_TEXT = 2000
LIVE = ("scheduled", "open")
KIND_LABEL = {"pulse": "Pulse", "enps": "eNPS", "engagement": "Engagement", "custom": "Custom"}
QUESTION_KIND_LABEL = {"rating": "Rating 1-5", "enps": "eNPS 0-10", "single": "One choice", "multi": "Several choices",
                       "text": "Text"}
STATUS_LABEL = {"draft": "Draft", "scheduled": "Scheduled", "open": "Open", "closed": "Closed"}
RATING_LABEL = {1: "Strongly disagree", 2: "Disagree", 3: "Neutral", 4: "Agree", 5: "Strongly agree"}


def _t(en: str, hi: str, ar: str, *more: str) -> dict:
    return dict(zip(ALL_LANGS, (en, hi, ar, *more)))


def _q(kind: str, text: dict, required: bool = True, options: list | None = None) -> dict:
    return {"kind": kind, "text": text, "required": required, "options": options or []}


ENPS_Q = _t("How likely are you to recommend this company to a friend or relative as a place to work?",
            "आप किसी दोस्त या रिश्तेदार को इस कंपनी में काम करने की सलाह कितनी हद तक देंगे?",
            "ما مدى احتمال أن توصي صديقًا أو قريبًا بالعمل في هذه الشركة؟",
            "काम करण्यासाठी ही कंपनी चांगली आहे असे तुम्ही मित्राला किंवा नातेवाइकाला कितपत सांगाल?",
            "இந்த நிறுவனத்தை வேலை செய்யும் இடமாக ஒரு நண்பர் அல்லது உறவினருக்குப் பரிந்துரைக்க எவ்வளவு வாய்ப்பு உள்ளது?",
            "పని చేయడానికి ఈ కంపెనీని మీ స్నేహితుడికి లేదా బంధువుకి సిఫార్సు చేసే అవకాశం ఎంత?",
            "ಕೆಲಸ ಮಾಡಲು ಈ ಕಂಪನಿಯನ್ನು ಸ್ನೇಹಿತರು ಅಥವಾ ಸಂಬಂಧಿಕರಿಗೆ ಶಿಫಾರಸು ಮಾಡುವ ಸಾಧ್ಯತೆ ಎಷ್ಟು?",
            "বন্ধু বা আত্মীয়কে কাজের জায়গা হিসেবে এই কোম্পানির কথা বলার সম্ভাবনা আপনার কতটা?",
            "ജോലി ചെയ്യാൻ പറ്റിയ സ്ഥലമായി ഈ കമ്പനിയെ ഒരു സുഹൃത്തിനോ ബന്ധുവിനോ നിങ്ങൾ എത്രത്തോളം ശുപാർശ ചെയ്യും?",
            "آپ کسی دوست یا رشتہ دار کو کام کرنے کے لیے اس کمپنی کا مشورہ دینے کا کتنا امکان رکھتے ہیں؟")

TEMPLATES = {
    "pulse": {
        "title": "Monthly pulse", "kind": "pulse", "repeat": "monthly",
        "description": "5 quick questions, every month",
        "questions": [
            _q("rating", _t("I feel safe at work.", "मैं काम पर सुरक्षित महसूस करता/करती हूँ।", "أشعر بالأمان في العمل.",
                            "मला कामावर सुरक्षित वाटते.", "வேலையில் நான் பாதுகாப்பாக உணர்கிறேன்.",
                            "పనిలో నాకు సురక్షితంగా అనిపిస్తుంది.", "ಕೆಲಸದ ಸ್ಥಳದಲ್ಲಿ ನಾನು ಸುರಕ್ಷಿತವಾಗಿದ್ದೇನೆ.",
                            "কাজের জায়গায় আমি নিরাপদ বোধ করি।", "ജോലിസ്ഥലത്ത് എനിക്ക് സുരക്ഷിതത്വം തോന്നുന്നു.",
                            "میں کام پر خود کو محفوظ محسوس کرتا/کرتی ہوں۔")),
            _q("rating", _t("My supervisor treats me fairly and with respect.",
                            "मेरे सुपरवाइज़र मेरे साथ ठीक और इज़्ज़त से पेश आते हैं।", "يعاملني مشرفي بعدل واحترام.",
                            "माझे सुपरवायझर मला न्यायाने आणि आदराने वागवतात.",
                            "என் மேற்பார்வையாளர் என்னை நியாயமாகவும் மரியாதையாகவும் நடத்துகிறார்.",
                            "నా సూపర్‌వైజర్ నన్ను న్యాయంగా, గౌరవంగా చూస్తారు.",
                            "ನನ್ನ ಮೇಲ್ವಿಚಾರಕರು ನನ್ನನ್ನು ನ್ಯಾಯವಾಗಿ ಮತ್ತು ಗೌರವದಿಂದ ನಡೆಸಿಕೊಳ್ಳುತ್ತಾರೆ.",
                            "আমার সুপারভাইজার আমার সাথে ন্যায্য আর সম্মানের সাথে ব্যবহার করেন।",
                            "എന്റെ സൂപ്പർവൈസർ എന്നോട് ന്യായമായും ബഹുമാനത്തോടെയും പെരുമാറുന്നു.",
                            "میرا سپروائزر میرے ساتھ انصاف اور عزت سے پیش آتا ہے۔")),
            _q("rating", _t("I have the tools and training I need to do my job well.",
                            "मेरे पास अपना काम अच्छी तरह करने के लिए ज़रूरी औज़ार और ट्रेनिंग है।",
                            "لديّ الأدوات والتدريب اللازم لأداء عملي بشكل جيد.",
                            "माझे काम चांगले करण्यासाठी लागणारी साधने आणि ट्रेनिंग माझ्याकडे आहे.",
                            "என் வேலையை நன்றாகச் செய்யத் தேவையான கருவிகளும் பயிற்சியும் என்னிடம் உள்ளன.",
                            "నా పని బాగా చేయడానికి కావాల్సిన పనిముట్లు, శిక్షణ నాకు ఉన్నాయి.",
                            "ನನ್ನ ಕೆಲಸವನ್ನು ಚೆನ್ನಾಗಿ ಮಾಡಲು ಬೇಕಾದ ಉಪಕರಣಗಳು ಮತ್ತು ತರಬೇತಿ ನನ್ನ ಬಳಿ ಇವೆ.",
                            "কাজ ভালোভাবে করার জন্য দরকারি যন্ত্রপাতি আর ট্রেনিং আমার আছে।",
                            "എന്റെ ജോലി നന്നായി ചെയ്യാൻ ആവശ്യമായ ഉപകരണങ്ങളും പരിശീലനവും എനിക്കുണ്ട്.",
                            "میرے پاس اپنا کام اچھی طرح کرنے کے لیے ضروری اوزار اور ٹریننگ ہے۔")),
            _q("rating", _t("I see myself still working here a year from now.",
                            "मैं खुद को एक साल बाद भी यहीं काम करते हुए देखता/देखती हूँ।", "أرى نفسي أعمل هنا بعد عام من الآن.",
                            "एका वर्षानंतरही मी इथेच काम करत असेन असे मला वाटते.",
                            "ஒரு வருடம் கழித்தும் நான் இங்கே வேலை செய்வேன் என்று நினைக்கிறேன்.",
                            "ఒక సంవత్సరం తర్వాత కూడా నేను ఇక్కడే పని చేస్తానని అనుకుంటున్నాను.",
                            "ಒಂದು ವರ್ಷದ ನಂತರವೂ ನಾನು ಇಲ್ಲಿ ಕೆಲಸ ಮಾಡುತ್ತಿರುತ್ತೇನೆ ಎಂದು ಅನಿಸುತ್ತದೆ.",
                            "এক বছর পরেও আমি নিজেকে এখানে কাজ করতে দেখি।",
                            "ഒരു വർഷം കഴിഞ്ഞും ഞാൻ ഇവിടെ തന്നെ ജോലി ചെയ്യുമെന്ന് കരുതുന്നു.",
                            "میں خود کو ایک سال بعد بھی یہاں کام کرتا/کرتی دیکھتا/دیکھتی ہوں۔")),
            _q("text", _t("What one thing would make work better for you?", "कौन-सी एक बात आपके काम को बेहतर बना सकती है?",
                          "ما الشيء الواحد الذي سيجعل عملك أفضل؟",
                          "कोणती एक गोष्ट तुमचे काम अधिक चांगले करेल?", "உங்கள் வேலையை மேம்படுத்த ஒரு விஷயம் என்ன?",
                          "మీకు పని ఇంకా బాగుండాలంటే ఏ ఒక్క విషయం మారాలి?",
                          "ನಿಮ್ಮ ಕೆಲಸವನ್ನು ಉತ್ತಮಗೊಳಿಸಲು ಯಾವ ಒಂದು ವಿಷಯ ಸಹಾಯ ಮಾಡುತ್ತದೆ?",
                          "কোন একটা জিনিস হলে আপনার কাজ আরও ভালো হবে?",
                          "ഏത് ഒരു കാര്യം മാറിയാൽ നിങ്ങളുടെ ജോലി കൂടുതൽ നന്നാകും?",
                          "کون سی ایک چیز آپ کے لیے کام کو بہتر بنا دے گی؟"), required=False),
        ],
    },
    "enps": {
        "title": "Employee Net Promoter Score", "kind": "enps", "repeat": "quarterly",
        "description": "The 0-10 question and why, every quarter",
        "questions": [
            _q("enps", ENPS_Q),
            _q("text", _t("What is the main reason for your score?", "आपके इस अंक का मुख्य कारण क्या है?",
                          "ما السبب الرئيسي لتقييمك؟",
                          "तुमच्या या गुणांचे मुख्य कारण काय आहे?", "உங்கள் மதிப்பெண்ணுக்கு முக்கியக் காரணம் என்ன?",
                          "మీ స్కోర్‌కి ముఖ్య కారణం ఏమిటి?", "ನಿಮ್ಮ ಅಂಕಕ್ಕೆ ಮುಖ್ಯ ಕಾರಣ ಏನು?",
                          "আপনার স্কোরের মূল কারণ কী?", "ഈ സ്കോർ നൽകാനുള്ള പ്രധാന കാരണം എന്താണ്?",
                          "آپ کے نمبر کی اصل وجہ کیا ہے؟"), required=False),
        ],
    },
    "engagement": {
        "title": "Engagement survey", "kind": "engagement", "repeat": "none",
        "description": "20 questions: the work, the supervisor, pay, safety, facilities, growth",
        "questions": [
            _q("rating", _t("I know what is expected of me at work.", "मुझे पता है कि काम पर मुझसे क्या उम्मीद की जाती है।",
                            "أعرف ما هو متوقع مني في العمل.",
                            "कामावर माझ्याकडून काय अपेक्षित आहे ते मला माहीत आहे.",
                            "வேலையில் என்னிடம் என்ன எதிர்பார்க்கப்படுகிறது என்று எனக்குத் தெரியும்.",
                            "పనిలో నా నుండి ఏం ఆశిస్తున్నారో నాకు తెలుసు.",
                            "ಕೆಲಸದಲ್ಲಿ ನನ್ನಿಂದ ಏನು ನಿರೀಕ್ಷಿಸಲಾಗಿದೆ ಎಂದು ನನಗೆ ಗೊತ್ತು.",
                            "কাজে আমার কাছ থেকে কী আশা করা হয় তা আমি জানি।",
                            "ജോലിയിൽ എന്നിൽ നിന്ന് എന്താണ് പ്രതീക്ഷിക്കുന്നതെന്ന് എനിക്കറിയാം.",
                            "مجھے معلوم ہے کہ کام پر مجھ سے کیا امید کی جاتی ہے۔")),
            _q("rating", _t("I have the tools, equipment and materials I need to do my work well.",
                            "मेरे पास अपना काम अच्छी तरह करने के लिए ज़रूरी औज़ार, उपकरण और सामग्री है।",
                            "لديّ الأدوات والمعدات والمواد التي أحتاجها لأداء عملي جيدًا.",
                            "माझे काम चांगले करण्यासाठी लागणारी साधने, उपकरणे आणि माल माझ्याकडे आहे.",
                            "என் வேலையை நன்றாகச் செய்யத் தேவையான கருவிகள், உபகரணங்கள், பொருட்கள் என்னிடம் உள்ளன.",
                            "నా పని బాగా చేయడానికి కావాల్సిన పనిముట్లు, పరికరాలు, సామగ్రి నాకు ఉన్నాయి.",
                            "ನನ್ನ ಕೆಲಸವನ್ನು ಚೆನ್ನಾಗಿ ಮಾಡಲು ಬೇಕಾದ ಉಪಕರಣಗಳು, ಸಲಕರಣೆಗಳು ಮತ್ತು ಸಾಮಗ್ರಿಗಳು ನನ್ನ ಬಳಿ ಇವೆ.",
                            "কাজ ভালোভাবে করার জন্য দরকারি যন্ত্রপাতি, সরঞ্জাম আর মালপত্র আমার আছে।",
                            "എന്റെ ജോലി നന്നായി ചെയ്യാൻ ആവശ്യമായ ടൂളുകളും ഉപകരണങ്ങളും സാധനങ്ങളും എനിക്കുണ്ട്.",
                            "میرے پاس اپنا کام اچھی طرح کرنے کے لیے ضروری اوزار، سامان اور میٹیریل ہے۔")),
            _q("rating", _t("I get the training I need to do my job safely and well.",
                            "मुझे अपना काम सुरक्षित और अच्छी तरह करने के लिए ज़रूरी ट्रेनिंग मिलती है।",
                            "أحصل على التدريب الذي أحتاجه لأداء عملي بأمان وإتقان.",
                            "माझे काम सुरक्षितपणे आणि चांगले करण्यासाठी लागणारे ट्रेनिंग मला मिळते.",
                            "என் வேலையைப் பாதுகாப்பாகவும் நன்றாகவும் செய்யத் தேவையான பயிற்சி எனக்குக் கிடைக்கிறது.",
                            "నా పనిని సురక్షితంగా, బాగా చేయడానికి కావాల్సిన శిక్షణ నాకు అందుతోంది.",
                            "ನನ್ನ ಕೆಲಸವನ್ನು ಸುರಕ್ಷಿತವಾಗಿ ಮತ್ತು ಚೆನ್ನಾಗಿ ಮಾಡಲು ಬೇಕಾದ ತರಬೇತಿ ನನಗೆ ಸಿಗುತ್ತದೆ.",
                            "কাজ নিরাপদে আর ভালোভাবে করার জন্য দরকারি ট্রেনিং আমি পাই।",
                            "എന്റെ ജോലി സുരക്ഷിതമായും നന്നായും ചെയ്യാൻ ആവശ്യമായ പരിശീലനം എനിക്ക് കിട്ടുന്നു.",
                            "مجھے اپنا کام محفوظ اور اچھی طرح کرنے کے لیے ضروری ٹریننگ ملتی ہے۔")),
            _q("rating", _t("I feel safe at my workplace.", "मैं अपनी काम की जगह पर सुरक्षित महसूस करता/करती हूँ।",
                            "أشعر بالأمان في مكان عملي.",
                            "माझ्या कामाच्या ठिकाणी मला सुरक्षित वाटते.",
                            "என் பணியிடத்தில் நான் பாதுகாப்பாக உணர்கிறேன்.",
                            "నా పని ప్రదేశంలో నాకు సురక్షితంగా అనిపిస్తుంది.",
                            "ನನ್ನ ಕೆಲಸದ ಸ್ಥಳದಲ್ಲಿ ನಾನು ಸುರಕ್ಷಿತವಾಗಿದ್ದೇನೆ.",
                            "আমার কাজের জায়গায় আমি নিরাপদ বোধ করি।",
                            "എന്റെ ജോലിസ്ഥലത്ത് എനിക്ക് സുരക്ഷിതത്വം തോന്നുന്നു.",
                            "میں اپنی کام کی جگہ پر خود کو محفوظ محسوس کرتا/کرتی ہوں۔")),
            _q("rating", _t("My supervisor treats me with respect.", "मेरे सुपरवाइज़र मेरे साथ सम्मान से पेश आते हैं।",
                            "يعاملني مشرفي باحترام.",
                            "माझे सुपरवायझर मला आदराने वागवतात.",
                            "என் மேற்பார்வையாளர் என்னை மரியாதையாக நடத்துகிறார்.",
                            "నా సూపర్‌వైజర్ నన్ను గౌరవంగా చూస్తారు.",
                            "ನನ್ನ ಮೇಲ್ವಿಚಾರಕರು ನನ್ನನ್ನು ಗೌರವದಿಂದ ನಡೆಸಿಕೊಳ್ಳುತ್ತಾರೆ.",
                            "আমার সুপারভাইজার আমার সাথে সম্মানের সাথে ব্যবহার করেন।",
                            "എന്റെ സൂപ്പർവൈസർ എന്നോട് ബഹുമാനത്തോടെ പെരുമാറുന്നു.",
                            "میرا سپروائزر میرے ساتھ عزت سے پیش آتا ہے۔")),
            _q("rating", _t("My supervisor gives me useful feedback on my work.",
                            "मेरे सुपरवाइज़र मुझे मेरे काम पर उपयोगी सुझाव देते हैं।", "يقدّم لي مشرفي ملاحظات مفيدة عن عملي.",
                            "माझे सुपरवायझर माझ्या कामाबद्दल उपयोगी फीडबॅक देतात.",
                            "என் மேற்பார்வையாளர் என் வேலை பற்றிப் பயனுள்ள கருத்து தருகிறார்.",
                            "నా సూపర్‌వైజర్ నా పనిపై ఉపయోగపడే సలహాలు ఇస్తారు.",
                            "ನನ್ನ ಮೇಲ್ವಿಚಾರಕರು ನನ್ನ ಕೆಲಸದ ಬಗ್ಗೆ ಉಪಯುಕ್ತ ಸಲಹೆ ನೀಡುತ್ತಾರೆ.",
                            "আমার সুপারভাইজার আমার কাজ নিয়ে কাজের মতামত দেন।",
                            "എന്റെ സൂപ്പർവൈസർ എന്റെ ജോലിയെക്കുറിച്ച് ഉപകാരപ്രദമായ അഭിപ്രായങ്ങൾ നൽകുന്നു.",
                            "میرا سپروائزر مجھے میرے کام پر مفید رائے دیتا ہے۔")),
            _q("rating", _t("When I do good work, it is noticed and recognised.",
                            "जब मैं अच्छा काम करता/करती हूँ, तो उस पर ध्यान दिया जाता है और सराहना होती है।",
                            "عندما أؤدي عملًا جيدًا، يُلاحَظ ذلك ويُقدَّر.",
                            "मी चांगले काम केले की त्याची दखल घेतली जाते आणि कौतुक होते.",
                            "நான் நல்ல வேலை செய்யும்போது, அது கவனிக்கப்பட்டுப் பாராட்டப்படுகிறது.",
                            "నేను మంచి పని చేసినప్పుడు, దాన్ని గమనించి గుర్తిస్తారు.",
                            "ನಾನು ಒಳ್ಳೆಯ ಕೆಲಸ ಮಾಡಿದಾಗ, ಅದನ್ನು ಗಮನಿಸಿ ಗುರುತಿಸಲಾಗುತ್ತದೆ.",
                            "আমি ভালো কাজ করলে তা নজরে আসে আর স্বীকৃতি পায়।",
                            "ഞാൻ നല്ല ജോലി ചെയ്യുമ്പോൾ അത് ശ്രദ്ധിക്കപ്പെടുകയും അംഗീകരിക്കപ്പെടുകയും ചെയ്യുന്നു.",
                            "جب میں اچھا کام کرتا/کرتی ہوں تو اسے دیکھا اور سراہا جاتا ہے۔")),
            _q("rating", _t("I am paid fairly for the work I do.", "मुझे मेरे काम के लिए उचित वेतन मिलता है।",
                            "أتقاضى أجرًا عادلًا مقابل العمل الذي أقوم به.",
                            "मी करत असलेल्या कामासाठी मला योग्य पगार मिळतो.",
                            "நான் செய்யும் வேலைக்கு நியாயமான சம்பளம் கிடைக்கிறது.",
                            "నేను చేసే పనికి న్యాయమైన జీతం వస్తుంది.",
                            "ನಾನು ಮಾಡುವ ಕೆಲಸಕ್ಕೆ ನನಗೆ ನ್ಯಾಯವಾದ ಸಂಬಳ ಸಿಗುತ್ತದೆ.",
                            "আমি যে কাজ করি তার জন্য ন্যায্য বেতন পাই।",
                            "ഞാൻ ചെയ്യുന്ന ജോലിക്ക് ന്യായമായ ശമ്പളം കിട്ടുന്നു.",
                            "مجھے اپنے کام کی مناسب تنخواہ ملتی ہے۔")),
            _q("rating", _t("My wages are paid correctly and on time.", "मेरा वेतन सही और समय पर मिलता है।",
                            "يُدفع راتبي بشكل صحيح وفي موعده.",
                            "माझा पगार बरोबर आणि वेळेवर मिळतो.", "என் சம்பளம் சரியாகவும் நேரத்திலும் கிடைக்கிறது.",
                            "నా జీతం సరిగ్గా, సమయానికి వస్తుంది.",
                            "ನನ್ನ ಸಂಬಳ ಸರಿಯಾಗಿ ಮತ್ತು ಸಮಯಕ್ಕೆ ಸರಿಯಾಗಿ ಸಿಗುತ್ತದೆ.",
                            "আমার মজুরি ঠিকঠাক আর সময়মতো দেওয়া হয়।",
                            "എന്റെ ശമ്പളം കൃത്യമായും സമയത്തും കിട്ടുന്നു.", "میری مزدوری صحیح اور وقت پر ملتی ہے۔")),
            _q("rating", _t("My shift timings and working hours are fair.", "मेरी शिफ़्ट का समय और काम के घंटे उचित हैं।",
                            "مواعيد مناوبتي وساعات عملي عادلة.",
                            "माझ्या शिफ्टच्या वेळा आणि कामाचे तास योग्य आहेत.",
                            "என் ஷிஃப்ட் நேரமும் வேலை நேரமும் நியாயமானவை.",
                            "నా షిఫ్ట్ సమయాలు, పని గంటలు న్యాయంగా ఉన్నాయి.",
                            "ನನ್ನ ಶಿಫ್ಟ್ ಸಮಯ ಮತ್ತು ಕೆಲಸದ ಗಂಟೆಗಳು ನ್ಯಾಯವಾಗಿವೆ.",
                            "আমার শিফটের সময় আর কাজের ঘণ্টা ন্যায্য।",
                            "എന്റെ ഷിഫ്റ്റ് സമയവും ജോലി സമയവും ന്യായമാണ്.",
                            "میری شفٹ کے اوقات اور کام کے گھنٹے مناسب ہیں۔")),
            _q("rating", _t("I can raise a problem or concern without fear.",
                            "मैं बिना डर के कोई समस्या या चिंता उठा सकता/सकती हूँ।", "أستطيع طرح أي مشكلة أو قلق دون خوف.",
                            "मी कोणतीही भीती न बाळगता समस्या किंवा चिंता मांडू शकतो/शकते.",
                            "பயமில்லாமல் ஒரு பிரச்சனை அல்லது கவலையைச் சொல்ல முடிகிறது.",
                            "భయం లేకుండా నేను ఒక సమస్య లేదా ఆందోళనను చెప్పగలను.",
                            "ನಾನು ಭಯವಿಲ್ಲದೆ ಸಮಸ್ಯೆ ಅಥವಾ ಕಾಳಜಿಯನ್ನು ಹೇಳಬಹುದು.",
                            "আমি ভয় ছাড়াই কোনো সমস্যা বা চিন্তার কথা বলতে পারি।",
                            "ഒരു പ്രശ്നമോ ആശങ്കയോ പേടിയില്ലാതെ എനിക്ക് പറയാൻ കഴിയും.",
                            "میں بغیر ڈر کے کوئی مسئلہ یا فکر بتا سکتا/سکتی ہوں۔")),
            _q("rating", _t("When I raise a problem, something is done about it.",
                            "जब मैं कोई समस्या उठाता/उठाती हूँ, तो उस पर कार्रवाई होती है।", "عندما أطرح مشكلة، يُتخذ إجراء بشأنها.",
                            "मी समस्या मांडली की त्यावर काहीतरी केले जाते.",
                            "நான் ஒரு பிரச்சனையைச் சொன்னால், அதற்கு ஏதாவது செய்யப்படுகிறது.",
                            "నేను సమస్య చెప్పినప్పుడు, దానిపై చర్య తీసుకుంటారు.",
                            "ನಾನು ಸಮಸ್ಯೆ ಹೇಳಿದಾಗ, ಅದರ ಬಗ್ಗೆ ಏನಾದರೂ ಕ್ರಮ ತೆಗೆದುಕೊಳ್ಳಲಾಗುತ್ತದೆ.",
                            "আমি কোনো সমস্যার কথা বললে তার জন্য কিছু করা হয়।",
                            "ഞാൻ ഒരു പ്രശ്നം പറയുമ്പോൾ അതിൽ നടപടി ഉണ്ടാകുന്നു.",
                            "جب میں کوئی مسئلہ بتاتا/بتاتی ہوں تو اس پر کچھ کیا جاتا ہے۔")),
            _q("rating", _t("The people in my team work well together.", "मेरी टीम के लोग मिलकर अच्छा काम करते हैं।",
                            "يعمل أفراد فريقي معًا بشكل جيد.",
                            "माझ्या टीममधील लोक मिळून चांगले काम करतात.",
                            "என் குழுவில் உள்ளவர்கள் ஒன்றாக நன்றாக வேலை செய்கிறார்கள்.",
                            "నా టీమ్‌లోని వారు కలిసి బాగా పనిచేస్తారు.",
                            "ನನ್ನ ತಂಡದ ಜನರು ಒಟ್ಟಾಗಿ ಚೆನ್ನಾಗಿ ಕೆಲಸ ಮಾಡುತ್ತಾರೆ.",
                            "আমার টিমের লোকেরা একসাথে ভালোভাবে কাজ করে।",
                            "എന്റെ ടീമിലെ ആളുകൾ ഒരുമിച്ച് നന്നായി ജോലി ചെയ്യുന്നു.",
                            "میری ٹیم کے لوگ مل کر اچھا کام کرتے ہیں۔")),
            _q("rating", _t("I am treated fairly whatever my religion, gender, caste, language or home country.",
                            "मेरे धर्म, लिंग, जाति, भाषा या देश से फ़र्क़ नहीं पड़ता, मेरे साथ उचित व्यवहार होता है।",
                            "أُعامَل بعدل مهما كان ديني أو كوني رجلاً أو امرأة أو طبقتي الاجتماعية أو لغتي أو بلدي.",
                            "माझा धर्म, लिंग, जात, भाषा किंवा मूळ देश कोणताही असो, मला न्यायाने वागवले जाते.",
                            "என் மதம், பாலினம், சாதி, மொழி அல்லது சொந்த நாடு எதுவாக இருந்தாலும் நான் நியாயமாக நடத்தப்படுகிறேன்.",
                            "నా మతం, లింగం, కులం, భాష లేదా స్వదేశం ఏదైనా, నన్ను న్యాయంగా చూస్తారు.",
                            "ನನ್ನ ಧರ್ಮ, ಲಿಂಗ, ಜಾತಿ, ಭಾಷೆ ಅಥವಾ ಊರಿನ ದೇಶ ಯಾವುದೇ ಇರಲಿ, ನನ್ನನ್ನು ನ್ಯಾಯವಾಗಿ ನಡೆಸಿಕೊಳ್ಳಲಾಗುತ್ತದೆ.",
                            "আমার ধর্ম, লিঙ্গ, জাত, ভাষা বা দেশ যা-ই হোক, আমার সাথে ন্যায্য ব্যবহার করা হয়।",
                            "എന്റെ മതം, ലിംഗം, ജാതി, ഭാഷ, സ്വന്തം നാട് എന്തായാലും എന്നോട് ന്യായമായി പെരുമാറുന്നു.",
                            "میرے ساتھ انصاف ہوتا ہے، چاہے میرا مذہب، جنس، ذات، زبان یا وطن کچھ بھی ہو۔")),
            _q("rating", _t("The canteen, drinking water, toilets and rest areas are clean and good enough.",
                            "कैंटीन, पीने का पानी, शौचालय और आराम की जगहें साफ़ और ठीक हैं।",
                            "المقصف ومياه الشرب ودورات المياه وأماكن الراحة نظيفة ومناسبة.",
                            "कॅन्टीन, पिण्याचे पाणी, शौचालये आणि विश्रांतीच्या जागा स्वच्छ आणि पुरेशा चांगल्या आहेत.",
                            "கேன்டீன், குடிநீர், கழிப்பறைகள், ஓய்வு இடங்கள் சுத்தமாகவும் போதுமானதாகவும் உள்ளன.",
                            "క్యాంటీన్, తాగునీరు, టాయిలెట్లు, విశ్రాంతి స్థలాలు శుభ్రంగా, సరిపడా ఉన్నాయి.",
                            "ಕ್ಯಾಂಟೀನ್, ಕುಡಿಯುವ ನೀರು, ಶೌಚಾಲಯಗಳು ಮತ್ತು ವಿಶ್ರಾಂತಿ ಸ್ಥಳಗಳು ಸ್ವಚ್ಛವಾಗಿವೆ ಮತ್ತು ಸಾಕಷ್ಟು ಚೆನ್ನಾಗಿವೆ.",
                            "ক্যান্টিন, খাওয়ার জল, শৌচাগার আর বিশ্রামের জায়গা পরিষ্কার আর যথেষ্ট ভালো।",
                            "കാന്റീൻ, കുടിവെള്ളം, ടോയ്ലറ്റുകൾ, വിശ്രമസ്ഥലങ്ങൾ എന്നിവ വൃത്തിയുള്ളതും മതിയായതുമാണ്.",
                            "کینٹین، پینے کا پانی، بیت الخلا اور آرام کی جگہیں صاف اور کافی اچھی ہیں۔")),
            _q("rating", _t("I can learn new skills and grow in this company.",
                            "मैं इस कंपनी में नए हुनर सीख सकता/सकती हूँ और आगे बढ़ सकता/सकती हूँ।",
                            "أستطيع تعلّم مهارات جديدة والتطور في هذه الشركة.",
                            "या कंपनीत मी नवीन कौशल्ये शिकू शकतो/शकते आणि पुढे जाऊ शकतो/शकते.",
                            "இந்த நிறுவனத்தில் புதிய திறமைகளைக் கற்று வளர முடிகிறது.",
                            "ఈ కంపెనీలో నేను కొత్త నైపుణ్యాలు నేర్చుకుని ఎదగగలను.",
                            "ಈ ಕಂಪನಿಯಲ್ಲಿ ನಾನು ಹೊಸ ಕೌಶಲ್ಯಗಳನ್ನು ಕಲಿತು ಬೆಳೆಯಬಹುದು.",
                            "এই কোম্পানিতে আমি নতুন দক্ষতা শিখতে আর এগিয়ে যেতে পারি।",
                            "ഈ കമ്പനിയിൽ എനിക്ക് പുതിയ കഴിവുകൾ പഠിക്കാനും വളരാനും കഴിയും.",
                            "میں اس کمپنی میں نئے ہنر سیکھ سکتا/سکتی ہوں اور آگے بڑھ سکتا/سکتی ہوں۔")),
            _q("rating", _t("I understand how my work helps the company succeed.",
                            "मैं समझता/समझती हूँ कि मेरा काम कंपनी की सफलता में कैसे मदद करता है।",
                            "أفهم كيف يساهم عملي في نجاح الشركة.",
                            "माझ्या कामामुळे कंपनीला यश मिळायला कशी मदत होते ते मला समजते.",
                            "என் வேலை நிறுவனத்தின் வெற்றிக்கு எப்படி உதவுகிறது என்று எனக்குப் புரிகிறது.",
                            "నా పని కంపెనీ విజయానికి ఎలా సహాయపడుతుందో నాకు అర్థమవుతుంది.",
                            "ನನ್ನ ಕೆಲಸ ಕಂಪನಿಯ ಯಶಸ್ಸಿಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡುತ್ತದೆ ಎಂದು ನನಗೆ ಅರ್ಥವಾಗಿದೆ.",
                            "আমার কাজ কীভাবে কোম্পানির সাফল্যে সাহায্য করে তা আমি বুঝি।",
                            "എന്റെ ജോലി കമ്പനിയുടെ വിജയത്തിന് എങ്ങനെ സഹായിക്കുന്നുവെന്ന് എനിക്ക് മനസ്സിലാകുന്നു.",
                            "میں سمجھتا/سمجھتی ہوں کہ میرا کام کمپنی کی کامیابی میں کیسے مدد کرتا ہے۔")),
            _q("rating", _t("I am proud to work here.", "मुझे यहाँ काम करने पर गर्व है।", "أفتخر بالعمل هنا.",
                            "इथे काम करण्याचा मला अभिमान आहे.", "இங்கே வேலை செய்வதில் பெருமைப்படுகிறேன்.",
                            "ఇక్కడ పనిచేయడం నాకు గర్వంగా ఉంది.", "ಇಲ್ಲಿ ಕೆಲಸ ಮಾಡಲು ನನಗೆ ಹೆಮ್ಮೆ ಇದೆ.",
                            "এখানে কাজ করে আমি গর্বিত।", "ഇവിടെ ജോലി ചെയ്യുന്നതിൽ എനിക്ക് അഭിമാനമുണ്ട്.",
                            "مجھے یہاں کام کرنے پر فخر ہے۔")),
            _q("enps", ENPS_Q),
            _q("text", _t("What should the company do to make this a better place to work?",
                          "इसे काम करने की बेहतर जगह बनाने के लिए कंपनी को क्या करना चाहिए?",
                          "ما الذي ينبغي على الشركة فعله لتصبح مكان عمل أفضل؟",
                          "काम करण्यासाठी ही जागा अधिक चांगली व्हावी म्हणून कंपनीने काय करायला हवे?",
                          "இதை வேலை செய்ய இன்னும் நல்ல இடமாக்க நிறுவனம் என்ன செய்ய வேண்டும்?",
                          "దీన్ని పని చేయడానికి ఇంకా మంచి చోటుగా మార్చడానికి కంపెనీ ఏం చేయాలి?",
                          "ಇದನ್ನು ಕೆಲಸ ಮಾಡಲು ಇನ್ನೂ ಒಳ್ಳೆಯ ಸ್ಥಳವನ್ನಾಗಿ ಮಾಡಲು ಕಂಪನಿ ಏನು ಮಾಡಬೇಕು?",
                          "কাজের জায়গা হিসেবে এটাকে আরও ভালো করতে কোম্পানির কী করা উচিত?",
                          "ഇതിനെ ജോലി ചെയ്യാൻ കൂടുതൽ നല്ല സ്ഥലമാക്കാൻ കമ്പനി എന്ത് ചെയ്യണം?",
                          "کمپنی کو کیا کرنا چاہیے تاکہ یہ کام کرنے کے لیے بہتر جگہ بنے؟"), required=False),
        ],
    },
}

# The person's messages (in-app and WhatsApp), in their language
MSG = {
    "en": {"invite": "A new survey: {title}", "invite_body": "Please answer by {day}. It takes a few minutes{anon}.",
           "anon": " and your answers are anonymous",
           "remind": "Reminder: {title}", "remind_body": "Please answer by {day}{anon}.",
           "wa_invite": "please answer the survey \"{title}\" by {day}{anon}: {link}",
           "wa_remind": "a reminder to answer the survey \"{title}\" by {day}: {link}", "app": "open Surveys in the HR app"},
    "hi": {"invite": "नया सर्वे: {title}", "invite_body": "कृपया {day} तक जवाब दें। इसमें कुछ ही मिनट लगेंगे{anon}।",
           "anon": " और आपके जवाब गुमनाम रहेंगे",
           "remind": "याद दिलाना: {title}", "remind_body": "कृपया {day} तक जवाब दें{anon}।",
           "wa_invite": "कृपया सर्वे \"{title}\" का जवाब {day} तक दें{anon}: {link}",
           "wa_remind": "याद दिला रहे हैं, कृपया सर्वे \"{title}\" का जवाब {day} तक दें: {link}", "app": "HR ऐप में सर्वे खोलें"},
    "ar": {"invite": "استبيان جديد: {title}", "invite_body": "يرجى الإجابة حتى {day}. يستغرق بضع دقائق{anon}.",
           "anon": " وإجاباتك مجهولة الهوية",
           "remind": "تذكير: {title}", "remind_body": "يرجى الإجابة حتى {day}{anon}.",
           "wa_invite": "يرجى الإجابة على الاستبيان \"{title}\" حتى {day}{anon}: {link}",
           "wa_remind": "تذكير بالإجابة على الاستبيان \"{title}\" حتى {day}: {link}", "app": "افتح الاستبيانات في تطبيق الموارد البشرية"},
    "mr": {
        "invite": "नवीन सर्व्हे: {title}",
        "invite_body": "कृपया {day} पर्यंत उत्तर द्या. यासाठी काही मिनिटेच लागतील{anon}.",
        "anon": " आणि तुमची उत्तरे निनावी राहतील",
        "remind": "आठवण: {title}",
        "remind_body": "कृपया {day} पर्यंत उत्तर द्या{anon}.",
        "wa_invite": "कृपया \"{title}\" या सर्व्हेचे उत्तर {day} पर्यंत द्या{anon}: {link}",
        "wa_remind": "आठवण: कृपया \"{title}\" या सर्व्हेचे उत्तर {day} पर्यंत द्या: {link}",
        "app": "HR ॲपमध्ये सर्व्हे उघडा",
    },
    "ta": {
        "invite": "புதிய கருத்துக்கணிப்பு: {title}",
        "invite_body": "{day}-க்குள் பதில் அளிக்கவும். சில நிமிடங்கள் ஆகும்{anon}.",
        "anon": ", உங்கள் பதில்கள் பெயர் இல்லாமல் இருக்கும்",
        "remind": "நினைவூட்டல்: {title}",
        "remind_body": "{day}-க்குள் பதில் அளிக்கவும்{anon}.",
        "wa_invite": "\"{title}\" கருத்துக்கணிப்புக்கு {day}-க்குள் பதில் அளிக்கவும்{anon}: {link}",
        "wa_remind": "\"{title}\" கருத்துக்கணிப்புக்கு {day}-க்குள் பதில் அளிக்க ஒரு நினைவூட்டல்: {link}",
        "app": "HR ஆப்பில் கருத்துக்கணிப்புகளைத் திறக்கவும்",
    },
    "te": {
        "invite": "కొత్త సర్వే: {title}",
        "invite_body": "దయచేసి {day}లోపు జవాబు ఇవ్వండి. దీనికి కొన్ని నిమిషాలే పడుతుంది{anon}.",
        "anon": ", మీ జవాబులు ఎవరివో తెలియదు",
        "remind": "గుర్తు: {title}",
        "remind_body": "దయచేసి {day}లోపు జవాబు ఇవ్వండి{anon}.",
        "wa_invite": "దయచేసి {day}లోపు \"{title}\" సర్వేకి జవాబు ఇవ్వండి{anon}: {link}",
        "wa_remind": "{day}లోపు \"{title}\" సర్వేకి జవాబు ఇవ్వమని గుర్తు చేస్తున్నాం: {link}",
        "app": "HR యాప్‌లో సర్వేలు తెరవండి",
    },
    "kn": {
        "invite": "ಹೊಸ ಸಮೀಕ್ಷೆ: {title}",
        "invite_body": "ದಯವಿಟ್ಟು {day} ರೊಳಗೆ ಉತ್ತರಿಸಿ. ಇದಕ್ಕೆ ಕೆಲವೇ ನಿಮಿಷ ಸಾಕು{anon}.",
        "anon": " ಮತ್ತು ನಿಮ್ಮ ಉತ್ತರಗಳು ಅನಾಮಧೇಯವಾಗಿರುತ್ತವೆ",
        "remind": "ಜ್ಞಾಪನೆ: {title}",
        "remind_body": "ದಯವಿಟ್ಟು {day} ರೊಳಗೆ ಉತ್ತರಿಸಿ{anon}.",
        "wa_invite": "ದಯವಿಟ್ಟು \"{title}\" ಸಮೀಕ್ಷೆಗೆ {day} ರೊಳಗೆ ಉತ್ತರಿಸಿ{anon}: {link}",
        "wa_remind": "\"{title}\" ಸಮೀಕ್ಷೆಗೆ {day} ರೊಳಗೆ ಉತ್ತರಿಸಲು ಜ್ಞಾಪನೆ: {link}",
        "app": "HR ಆ್ಯಪ್‌ನಲ್ಲಿ ಸಮೀಕ್ಷೆಗಳನ್ನು ತೆರೆಯಿರಿ",
    },
    "bn": {
        "invite": "নতুন সমীক্ষা: {title}",
        "invite_body": "{day}-এর মধ্যে উত্তর দিন। কয়েক মিনিট লাগবে{anon}।",
        "anon": " আর আপনার উত্তর নাম ছাড়া থাকবে",
        "remind": "রিমাইন্ডার: {title}",
        "remind_body": "{day}-এর মধ্যে উত্তর দিন{anon}।",
        "wa_invite": "{day}-এর মধ্যে \"{title}\" সমীক্ষার উত্তর দিন{anon}: {link}",
        "wa_remind": "মনে করিয়ে দিচ্ছি, {day}-এর মধ্যে \"{title}\" সমীক্ষার উত্তর দিন: {link}",
        "app": "HR অ্যাপে সমীক্ষা খুলুন",
    },
    "ml": {
        "invite": "പുതിയ സർവേ: {title}",
        "invite_body": "{day}-നകം മറുപടി നൽകൂ. കുറച്ച് മിനിറ്റ് മാത്രം മതി{anon}.",
        "anon": ", മറുപടി നൽകിയത് ആരാണെന്ന് ആരും അറിയില്ല",
        "remind": "ഓർമ്മപ്പെടുത്തൽ: {title}",
        "remind_body": "{day}-നകം മറുപടി നൽകൂ{anon}.",
        "wa_invite": "\"{title}\" സർവേയ്ക്ക് {day}-നകം മറുപടി നൽകൂ{anon}: {link}",
        "wa_remind": "ഓർമ്മപ്പെടുത്തൽ: \"{title}\" സർവേയ്ക്ക് {day}-നകം മറുപടി നൽകൂ: {link}",
        "app": "HR ആപ്പിൽ സർവേകൾ തുറക്കൂ",
    },
    "ur": {
        "invite": "نیا سروے: {title}",
        "invite_body": "براہ کرم {day} تک جواب دیں۔ اس میں چند منٹ لگتے ہیں{anon}۔",
        "anon": " اور آپ کے جواب گمنام ہیں",
        "remind": "یاد دہانی: {title}",
        "remind_body": "براہ کرم {day} تک جواب دیں{anon}۔",
        "wa_invite": "براہ کرم {day} تک سروے \"{title}\" کا جواب دیں{anon}: {link}",
        "wa_remind": "یاد دہانی: {day} تک سروے \"{title}\" کا جواب دیں: {link}",
        "app": "HR ایپ میں \"سروے\" کھولیں",
    },
}


# ─────────────────────────────────────────────────────────────── small helpers

def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _iso(d) -> str | None:
    if d is None:
        return None
    return d.isoformat() + ("Z" if isinstance(d, datetime) and d.tzinfo is None else "")


def _day(d: date | None) -> str:
    if not d:
        return ""
    return f"{d:%d %b}" if d.year == date.today().year else f"{d:%d %b %Y}"


def _date(v) -> date | None:
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _ids(v) -> list[int]:
    out = []
    for x in v or []:
        try:
            out.append(int(x))
        except (TypeError, ValueError):
            continue
    return sorted(set(out))


def _add_months(d: date, n: int) -> date:
    import calendar
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def is_hr(user: Employee) -> bool:
    return user.role == "admin"


def is_worker(e: Employee) -> bool:
    """Shop floor: paid by the day / hour / piece, from an agency, or with a skill grade (as in performance)."""
    from app.services.performance import is_worker as _w
    return _w(e)


def lang_of(user: Employee | None) -> str:
    lang = (getattr(user, "language", None) or "en")[:2]
    return lang if lang in ALL_LANGS else "en"


def pick(texts, lang: str = "en") -> str:
    """The text in this language, else English, else whatever there is."""
    if isinstance(texts, str):
        return texts
    t = texts or {}
    return ((t.get(lang) or "").strip() or (t.get("en") or "").strip()
            or next((str(v).strip() for v in t.values() if v and str(v).strip()), ""))


def _texts(v, field: str, msg: str, max_len: int = 500, required: bool = True) -> dict | None:
    """{en, hi, ar} from a dict or a plain (English) string; English needed."""
    if isinstance(v, str):
        v = {"en": v}
    v = v if isinstance(v, dict) else {}
    out = {k: str(v.get(k) or "").strip()[:max_len] for k in LANGS if str(v.get(k) or "").strip()}
    if not out.get("en") or len(out["en"]) < 2:
        if required:
            raise _err(field, msg)
        return None
    return out


def _person(e: Employee | None) -> dict | None:
    if e is None:
        return None
    return {"id": e.id, "name": e.name, "employee_code": e.employee_code, "department": e.department}


def _audit(db: Session, action: str, by: int | None, details: dict, request=None, sid: int | None = None) -> None:
    from app.services.audit_service import log_action
    log_action(db, action, by, details, request=request, resource_type="survey" if sid else None, resource_id=sid)


def _whatsapp(db: Session, emp: Employee | None, text: str) -> None:
    """On WhatsApp too, if they said yes to it (messaging checks the opt-in). Never raises."""
    if emp is None:
        return
    try:
        from app.services import messaging
        messaging.notify_employee(db, emp, "hr_message", name=(emp.name or "").split(" ")[0], message=text)
    except Exception:  # noqa: BLE001
        log.warning("surveys: WhatsApp message failed", exc_info=True)


def _link(s: Survey, lang: str) -> str:
    from app.core.config import settings
    base = (getattr(settings, "PUBLIC_APP_URL", "") or "").rstrip("/")
    return f"{base}/surveys/{s.id}" if base else MSG[lang]["app"]


def _tell(db: Session, s: Survey, emp: Employee, reminder: bool) -> None:
    """In the app always; on WhatsApp only when the survey's WhatsApp box is ticked (and the person opted in)."""
    from app.services.notification_service import notify
    lang = lang_of(emp)
    m = MSG[lang]
    anon = m["anon"] if s.anonymous else ""
    from app.services.messaging import local_months
    day = local_months(_day(s.closes_on), lang)
    if reminder:
        title, body = m["remind"].format(title=s.title), m["remind_body"].format(day=day, anon=anon)
    else:
        title, body = m["invite"].format(title=s.title), m["invite_body"].format(day=day, anon=anon)
    notify(db, emp.id, title=title[:200], message=body, category="task", link=f"/surveys/{s.id}", commit=False)
    if s.whatsapp:
        key = "wa_remind" if reminder else "wa_invite"
        _whatsapp(db, emp, m[key].format(title=s.title, day=day, anon=anon, link=_link(s, lang)))


# ─────────────────────────────────────────────────────────────── templates

def templates() -> list[dict]:
    return [{"key": k, "title": t["title"], "kind": t["kind"], "repeat": t["repeat"], "description": t["description"],
             "question_count": len(t["questions"]),
             "questions": [{**q, "text": dict(q["text"])} for q in t["questions"]]} for k, t in TEMPLATES.items()]


# ─────────────────────────────────────────────────────────────── the audience

def audience(db: Session, entity_ids=None, location_ids=None, department_ids=None, worker_type: str = "all") -> list[Employee]:
    """Active people matching every filter that is set (an empty filter = all)."""
    from app.services import org_scope
    ents, locs, depts = _ids(entity_ids), _ids(location_ids), _ids(department_ids)
    q = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
    if locs:
        q = q.filter(Employee.location_id.in_(locs))
    if depts:
        q = q.filter(Employee.department_id.in_(depts))
    cache: dict = {}
    out = []
    for e in q.order_by(Employee.name, Employee.id):
        if ents:
            if e.location_id not in cache:
                ent = org_scope.entity_of(db, e)
                cache[e.location_id] = ent.id if ent else None
            if cache[e.location_id] not in ents:
                continue
        w = is_worker(e)
        if (worker_type == "worker" and not w) or (worker_type == "staff" and w):
            continue
        out.append(e)
    return out


def survey_audience(db: Session, s: Survey) -> list[Employee]:
    return audience(db, s.entity_ids, s.location_ids, s.department_ids, s.worker_type or "all")


def audience_preview(db: Session, d: dict) -> dict:
    wt = d.get("worker_type") or "all"
    if wt not in WORKER_TYPES:
        raise _err("worker_type", "Everyone, shop floor or staff")
    people = audience(db, d.get("entity_ids"), d.get("location_ids"), d.get("department_ids"), wt)
    workers = sum(1 for e in people if is_worker(e))
    return {"count": len(people), "workers": workers, "staff": len(people) - workers, "small": len(people) < MIN_GROUP}


# ─────────────────────────────────────────────────────────────── building a survey

def _clean_questions(raw) -> list[dict]:
    if not isinstance(raw, list) or not raw:
        raise _err("questions", "Add at least one question")
    if len(raw) > MAX_QUESTIONS:
        raise _err("questions", f"Up to {MAX_QUESTIONS} questions")
    out = []
    for i, q in enumerate(raw):
        q = q if isinstance(q, dict) else {}
        kind = q.get("kind")
        if kind not in QUESTION_KINDS:
            raise _err(f"questions.{i}.kind", "Choose the type of question")
        text = _texts(q.get("text"), f"questions.{i}.text", "Write the question in English", max_len=500)
        opts: list[dict] = []
        if kind in ("single", "multi"):
            used: set = set()
            for j, o in enumerate(q.get("options") or []):
                raw_text = o.get("text") if isinstance(o, dict) else o
                ot = _texts(raw_text, f"questions.{i}.options.{j}", "Write the choice in English", max_len=120)
                key = str(o.get("key") or "").strip()[:20] if isinstance(o, dict) else ""
                if not key or key in used:
                    n = len(used) + 1
                    while f"o{n}" in used:
                        n += 1
                    key = f"o{n}"
                used.add(key)
                opts.append({"key": key, "text": ot})
            if not 2 <= len(opts) <= 12:
                raise _err(f"questions.{i}.options", "2 to 12 choices")
        out.append({"kind": kind, "text": text, "options": opts, "required": bool(q.get("required", kind != "text"))})
    return out


def save_survey(db: Session, hr: Employee, s: Survey | None, d: dict, request=None) -> Survey:
    """A new draft, or changes to one. Once open (or scheduled) only the title, the last day and WhatsApp change."""
    today = date.today()
    if s is not None and s.status == "closed":
        raise HTTPException(409, "This survey is closed")
    tpl = TEMPLATES.get(d.get("template") or "") if s is None else None
    if s is not None and s.status in LIVE:
        if d.get("title") is not None:
            title = str(d["title"]).strip()
            if len(title) < 3:
                raise _err("title", "A title, e.g. Monthly pulse")
            s.title = title[:160]
        if d.get("closes_on") is not None:
            closes = _date(d["closes_on"])
            if closes is None or closes < today or (s.opens_on and closes < s.opens_on):
                raise _err("closes_on", "The last day is today or later")
            s.closes_on = closes
        if d.get("whatsapp") is not None:
            s.whatsapp = bool(d["whatsapp"])
        if d.get("anonymous") is not None and bool(d["anonymous"]) != s.anonymous:
            raise _err("anonymous", "Anonymous or named can't change once the survey is open")
        db.commit()
        _audit(db, "survey_updated", hr.id, {"title": s.title}, request=request, sid=s.id)
        return s

    old = s                                                  # (s is a new row further down)
    cur = (lambda k, dflt=None: getattr(old, k) if old is not None else dflt)
    val = (lambda k, dflt=None: d.get(k) if d.get(k) is not None else cur(k, dflt))
    title = str(val("title", tpl["title"] if tpl else "") or "").strip()
    if len(title) < 3:
        raise _err("title", "A title, e.g. Monthly pulse")
    kind = val("kind", tpl["kind"] if tpl else "custom")
    if kind not in SURVEY_KINDS:
        raise _err("kind", "Pulse, eNPS, engagement or custom")
    raw_q = d.get("questions")
    if raw_q is None:
        raw_q = ([dict(q) for q in tpl["questions"]] if tpl else
                 [{"kind": q.kind, "text": q.text, "options": q.options, "required": q.required} for q in s.questions] if s else [])
    questions = _clean_questions(raw_q)
    opens = _date(val("opens_on", today)) or today
    closes = _date(val("closes_on"))
    if closes is None:
        raise _err("closes_on", "The last day to answer")
    if closes < opens:
        raise _err("closes_on", "The last day is on or after the first")
    repeat = val("repeat", tpl["repeat"] if tpl else "none")
    if repeat not in REPEATS:
        raise _err("repeat", "Once, monthly or quarterly")
    if repeat == "monthly" and (closes - opens).days >= 28:
        raise _err("closes_on", "A monthly survey closes within 4 weeks of opening")
    if repeat == "quarterly" and (closes - opens).days >= 85:
        raise _err("closes_on", "A quarterly survey closes within 12 weeks of opening")
    wt = val("worker_type", "all")
    if wt not in WORKER_TYPES:
        raise _err("worker_type", "Everyone, shop floor or staff")
    intro = d.get("intro") if "intro" in d else cur("intro")
    intro = _texts(intro, "intro", "The introduction in English", max_len=1000, required=False) if intro else None
    anonymous, whatsapp = bool(val("anonymous", True)), bool(val("whatsapp", False))
    filters = {k: _ids(d[k]) if d.get(k) is not None else list(cur(k) or []) for k in ("entity_ids", "location_ids", "department_ids")}
    if s is None:
        s = Survey(created_by=hr.id, status="draft")
        db.add(s)
    s.title, s.kind, s.intro, s.repeat, s.worker_type = title[:160], kind, intro, repeat, wt
    s.opens_on, s.closes_on = opens, closes
    s.anonymous, s.whatsapp = anonymous, whatsapp
    s.entity_ids, s.location_ids, s.department_ids = filters["entity_ids"], filters["location_ids"], filters["department_ids"]
    s.questions.clear()
    db.flush()
    for i, q in enumerate(questions):
        s.questions.append(SurveyQuestion(position=i, **q))
    db.commit()
    _audit(db, "survey_saved", hr.id, {"title": s.title, "questions": len(questions), "anonymous": s.anonymous},
           request=request, sid=s.id)
    return s


def delete_draft(db: Session, hr: Employee, s: Survey, request=None) -> None:
    if s.status != "draft":
        raise HTTPException(409, "Only a draft can be deleted; close an open survey instead")
    _audit(db, "survey_deleted", hr.id, {"title": s.title}, request=request, sid=s.id)
    db.delete(s)
    db.commit()


def _start(db: Session, s: Survey, today: date) -> int:
    """Invite the audience (as it is today) and tell them."""
    people = survey_audience(db, s)
    have = {i for (i,) in db.query(SurveyInvite.employee_id).filter(SurveyInvite.survey_id == s.id)}
    for e in people:
        if e.id not in have:
            db.add(SurveyInvite(survey_id=s.id, employee_id=e.id, answered=False))
    s.status, s.opened_at = "open", datetime.utcnow()
    if not s.opens_on or s.opens_on > today:
        s.opens_on = today
    db.flush()
    for e in people:
        if e.id not in have:
            _tell(db, s, e, reminder=False)
    db.commit()
    return len(people)


def open_survey(db: Session, hr: Employee, s: Survey, request=None, today: date | None = None) -> dict:
    today = today or date.today()
    if s.status != "draft":
        raise HTTPException(409, f"This survey is {STATUS_LABEL.get(s.status, s.status).lower()}")
    if not s.questions:
        raise _err("questions", "Add at least one question")
    if s.opens_on is None or s.opens_on < today:
        s.opens_on = today
    if s.closes_on is None or s.closes_on < s.opens_on:
        raise _err("closes_on", "The last day is today or later")
    if not survey_audience(db, s):
        raise _err("audience", "No one matches this audience")
    s.series_id = s.series_id or s.id
    if s.opens_on > today:
        s.status = "scheduled"
        db.commit()
        invited = 0
    else:
        invited = _start(db, s, today)
    _audit(db, "survey_opened", hr.id, {"title": s.title, "status": s.status, "invited": invited, "anonymous": s.anonymous,
                                         "whatsapp": s.whatsapp}, request=request, sid=s.id)
    return {"status": s.status, "invited": invited}


def _next_round(db: Session, s: Survey, today: date) -> Survey | None:
    if s.repeat not in ("monthly", "quarterly") or not s.opens_on or not s.closes_on:
        return None
    sid = s.series_id or s.id
    if db.query(Survey.id).filter(Survey.series_id == sid, Survey.round_no == s.round_no + 1).first():
        return None
    opens = _add_months(s.opens_on, 1 if s.repeat == "monthly" else 3)
    opens = max(opens, today)
    n = Survey(title=s.title, intro=s.intro, kind=s.kind, anonymous=s.anonymous, whatsapp=s.whatsapp,
               entity_ids=list(s.entity_ids or []), location_ids=list(s.location_ids or []),
               department_ids=list(s.department_ids or []), worker_type=s.worker_type, opens_on=opens,
               closes_on=opens + (s.closes_on - s.opens_on), repeat=s.repeat, series_id=sid, round_no=s.round_no + 1,
               status="scheduled", created_by=s.created_by)
    for q in s.questions:
        n.questions.append(SurveyQuestion(position=q.position, kind=q.kind, text=dict(q.text or {}),
                                          options=[dict(o) for o in q.options or []], required=q.required))
    db.add(n)
    db.flush()
    if opens <= today:
        _start(db, n, today)
    db.commit()
    return n


def close_survey(db: Session, s: Survey, by: Employee | None = None, stop_repeat: bool = False, request=None,
                 today: date | None = None) -> Survey | None:
    """Closed; a repeating survey's next round is made (and opened if its day has come). Returns that round."""
    today = today or date.today()
    if s.status not in LIVE:
        raise HTTPException(409, "Only an open or scheduled survey can be closed")
    s.status, s.closed_at = "closed", datetime.utcnow()
    if stop_repeat:
        s.repeat = "none"
    db.commit()
    if by is not None:
        _audit(db, "survey_closed", by.id, {"title": s.title, "stop_repeat": stop_repeat}, request=request, sid=s.id)
    return _next_round(db, s, today)


# ─────────────────────────────────────────────────────────────── answering

def _invite(db: Session, s: Survey, user: Employee) -> SurveyInvite | None:
    return db.query(SurveyInvite).filter(SurveyInvite.survey_id == s.id, SurveyInvite.employee_id == user.id).first()


def can_answer(s: Survey, inv: SurveyInvite | None, today: date | None = None) -> bool:
    today = today or date.today()
    return bool(inv and not inv.answered and s.status == "open" and (s.closes_on is None or today <= s.closes_on))


def _value(q: SurveyQuestion, v):
    """(number, choices, text) or None when not answered; raises ValueError with the message."""
    if v is None or v == "" or v == []:
        return None
    if q.kind in ("rating", "enps"):
        if isinstance(v, bool):
            raise ValueError("Choose a number")
        try:
            n = int(v)
        except (TypeError, ValueError):
            raise ValueError("Choose a number") from None
        lo, hi = (1, 5) if q.kind == "rating" else (0, 10)
        if n != v and str(n) != str(v).strip() or not lo <= n <= hi:
            raise ValueError(f"Choose {lo} to {hi}")
        return n, None, None
    keys = [o.get("key") for o in q.options or []]
    if q.kind == "single":
        if isinstance(v, list):
            if len(v) != 1:
                raise ValueError("Choose one")
            v = v[0]
        if str(v) not in keys:
            raise ValueError("Choose one of the choices")
        return None, [str(v)], None
    if q.kind == "multi":
        vals = v if isinstance(v, list) else [v]
        vals = [str(x) for x in vals]
        if any(x not in keys for x in vals):
            raise ValueError("Choose from the choices")
        vals = [k for k in keys if k in set(vals)]
        return (None, vals, None) if vals else None
    text = str(v).strip()
    if not text:
        return None
    if len(text) > MAX_TEXT:
        raise ValueError(f"Up to {MAX_TEXT} characters")
    return None, None, text


def respond(db: Session, user: Employee, s: Survey, answers: dict, today: date | None = None) -> dict:
    """The person answers, once. Anonymous: the response keeps only their department, site, entity and worker type."""
    from app.services import org_scope
    today = today or date.today()
    if s.status != "open" or (s.closes_on and today > s.closes_on):
        raise HTTPException(409, "This survey is closed")
    inv = _invite(db, s, user)
    if inv is None:
        raise HTTPException(403, "This survey is not for you")
    if inv.answered:
        raise HTTPException(409, "You have already answered this survey")
    given, unknown = {}, []
    ids = {q.id for q in s.questions}
    for k, v in (answers or {}).items():
        try:
            given[int(k)] = v
        except (TypeError, ValueError):
            unknown.append(str(k))
            continue
        if int(k) not in ids:
            unknown.append(str(k))
    if unknown:
        raise _err("answers", f"Not questions of this survey: {', '.join(unknown[:20])}")
    errors, rows = [], []
    for q in s.questions:
        try:
            got = _value(q, given.get(q.id))
        except ValueError as e:
            errors.append({"loc": ["body", "answers", str(q.id)], "msg": str(e), "type": "value_error"})
            continue
        if got is None:
            if q.required:
                errors.append({"loc": ["body", "answers", str(q.id)], "msg": "Please answer this question", "type": "value_error"})
            continue
        rows.append((q, got))
    if errors:
        raise HTTPException(422, errors)
    if not rows:
        raise _err("answers", "Answer at least one question")
    # Answer once: flip the flag only if it is still off (two taps at once: the second gets the 409)
    n = (db.query(SurveyInvite).filter(SurveyInvite.id == inv.id, SurveyInvite.answered == False)  # noqa: E712
         .update({"answered": True}, synchronize_session=False))
    if n != 1:
        db.rollback()
        raise HTTPException(409, "You have already answered this survey")
    ent = org_scope.entity_of(db, user)
    r = SurveyResponse(survey_id=s.id, department=((user.department or "")[:120] or None), location_id=user.location_id,
                       entity_id=ent.id if ent else None, worker_type="worker" if is_worker(user) else "staff")
    if not s.anonymous:
        r.respondent_id, r.submitted_on = user.id, today
    db.add(r)
    db.flush()
    for q, (num, ch, text) in rows:
        db.add(SurveyAnswer(response_id=r.id, question_id=q.id, survey_id=s.id, number=num, choices=ch, text=text))
    db.commit()
    db.refresh(inv)
    return {"ok": True, "anonymous": s.anonymous}


# ─────────────────────────────────────────────────────────────── views

def _counts(db: Session, ids: list[int]) -> dict[int, tuple[int, int]]:
    from sqlalchemy import case, func
    if not ids:
        return {}
    rows = (db.query(SurveyInvite.survey_id, func.count(SurveyInvite.id),
                     func.sum(case((SurveyInvite.answered == True, 1), else_=0)))  # noqa: E712
            .filter(SurveyInvite.survey_id.in_(ids)).group_by(SurveyInvite.survey_id))
    return {sid: (int(n or 0), int(a or 0)) for sid, n, a in rows}


def _rate(invited: int, answered: int) -> int | None:
    return round(answered * 100 / invited) if invited else None


def survey_row(s: Survey, counts: tuple[int, int] | None = None) -> dict:
    invited, answered = counts or (0, 0)
    return {"id": s.id, "title": s.title, "kind": s.kind, "kind_label": KIND_LABEL.get(s.kind, s.kind),
            "status": s.status, "status_label": STATUS_LABEL.get(s.status, s.status), "anonymous": s.anonymous,
            "whatsapp": s.whatsapp, "opens_on": _iso(s.opens_on), "closes_on": _iso(s.closes_on), "repeat": s.repeat,
            "series_id": s.series_id, "round_no": s.round_no, "question_count": len(s.questions),
            "invited": invited, "answered": answered, "rate": _rate(invited, answered),
            "created_at": _iso(s.created_at), "shared_at": _iso(s.shared_at)}


def admin_list(db: Session) -> list[dict]:
    rows = db.query(Survey).order_by(Survey.created_at.desc(), Survey.id.desc()).limit(500).all()
    counts = _counts(db, [s.id for s in rows])
    return [survey_row(s, counts.get(s.id)) for s in rows]


def _question_view(q: SurveyQuestion, lang: str) -> dict:
    return {"id": q.id, "position": q.position, "kind": q.kind, "kind_label": QUESTION_KIND_LABEL.get(q.kind, q.kind),
            "required": q.required, "texts": dict(q.text or {}), "text": pick(q.text, lang),
            "options": [{"key": o.get("key"), "texts": dict(o.get("text") or {}), "text": pick(o.get("text"), lang)}
                        for o in q.options or []]}


def admin_view(db: Session, s: Survey) -> dict:
    counts = _counts(db, [s.id]).get(s.id)
    return {**survey_row(s, counts), "intro": s.intro or None, "entity_ids": s.entity_ids or [],
            "location_ids": s.location_ids or [], "department_ids": s.department_ids or [], "worker_type": s.worker_type,
            "questions": [_question_view(q, "en") for q in s.questions], "summary": s.summary,
            "summary_at": _iso(s.summary_at)}


def answer_view(db: Session, user: Employee, s: Survey, lang: str | None = None) -> dict:
    """What the person sees to answer (the server picks the text in their language, falling back to English;
    every language's text is there too so the page can follow the language switch)."""
    inv = _invite(db, s, user)
    if inv is None and not is_hr(user):
        raise HTTPException(404, "This survey is not for you")
    if s.status == "draft" and not is_hr(user):
        raise HTTPException(404, "This survey is not for you")
    lang = lang if lang in ALL_LANGS else lang_of(user)
    return {"id": s.id, "title": s.title, "kind": s.kind, "anonymous": s.anonymous, "status": s.status,
            "opens_on": _iso(s.opens_on), "closes_on": _iso(s.closes_on), "round_no": s.round_no,
            "intro": pick(s.intro, lang) if s.intro else "", "intros": dict(s.intro or {}), "lang": lang,
            "questions": [_question_view(q, lang) for q in s.questions],
            "invited": inv is not None, "answered": bool(inv and inv.answered), "can_answer": can_answer(s, inv),
            "preview": inv is None}


def my_page(db: Session, user: Employee) -> dict:
    today = date.today()
    rows = (db.query(SurveyInvite, Survey).join(Survey, Survey.id == SurveyInvite.survey_id)
            .filter(SurveyInvite.employee_id == user.id, Survey.status.in_(("open", "closed")))
            .order_by(Survey.closes_on.desc(), Survey.id.desc()).limit(200).all())
    out_open, done, missed = [], [], []
    for inv, s in rows:
        item = {"id": s.id, "title": s.title, "kind": s.kind, "anonymous": s.anonymous, "closes_on": _iso(s.closes_on),
                "question_count": len(s.questions), "status": s.status, "answered": inv.answered}
        if can_answer(s, inv, today):
            out_open.append(item)
        elif inv.answered:
            done.append(item)
        else:
            missed.append(item)
    out_open.sort(key=lambda x: x["closes_on"] or "")
    return {"open": out_open, "answered": done, "missed": missed[:20]}


def my_open_count(db: Session, user: Employee) -> int:
    today = date.today()
    return (db.query(SurveyInvite.id).join(Survey, Survey.id == SurveyInvite.survey_id)
            .filter(SurveyInvite.employee_id == user.id, SurveyInvite.answered == False,  # noqa: E712
                    Survey.status == "open", Survey.closes_on >= today).count())


def inbox_items(db: Session, user: Employee) -> list[dict]:
    """The person's surveys to answer (kind "survey", no actions: it opens /surveys/:id)."""
    today = date.today()
    out = []
    for inv, s in (db.query(SurveyInvite, Survey).join(Survey, Survey.id == SurveyInvite.survey_id)
                   .filter(SurveyInvite.employee_id == user.id, SurveyInvite.answered == False,  # noqa: E712
                           Survey.status == "open", Survey.closes_on >= today)
                   .order_by(Survey.closes_on).limit(50)):
        n = len(s.questions)
        out.append({"kind": "survey", "id": f"survey-{s.id}", "title": s.title,
                    "subtitle": f"{n} question{'' if n == 1 else 's'} · closes {_day(s.closes_on)}"
                                + (" · anonymous" if s.anonymous else " · named"),
                    "employee": None, "created_at": _iso(s.opened_at or s.created_at),
                    "overdue": bool(s.closes_on and s.closes_on <= today), "link": f"/surveys/{s.id}", "actions": []})
    return out


# ─────────────────────────────────────────────────────────────── results (the rule of 5)

def _responses(db: Session, s: Survey) -> list[SurveyResponse]:
    """This survey's responses that the viewer may count: a scoped HR head only their entities'."""
    from app.services import org_scope
    q = db.query(SurveyResponse).filter(SurveyResponse.survey_id == s.id)
    scope = org_scope.current(db)
    if scope is not None:
        q = q.filter(SurveyResponse.entity_id.in_(sorted(scope.entity_ids) or [-1]))
    return q.order_by(SurveyResponse.id).all()


def _answers(db: Session, s: Survey, resp_ids: set) -> dict[str, dict[int, SurveyAnswer]]:
    out: dict[str, dict[int, SurveyAnswer]] = {rid: {} for rid in resp_ids}
    if not resp_ids:
        return out
    for a in db.query(SurveyAnswer).filter(SurveyAnswer.survey_id == s.id):
        if a.response_id in out:
            out[a.response_id][a.question_id] = a
    return out


def enps_of(numbers: list[int]) -> dict | None:
    """% of 9-10 (promoters) minus % of 0-6 (detractors), a whole number from -100 to 100."""
    nums = [int(x) for x in numbers if x is not None]
    if not nums:
        return None
    p = sum(1 for x in nums if x >= 9)
    d = sum(1 for x in nums if x <= 6)
    raw = (p - d) * 100 / len(nums)
    score = int(raw + 0.5) if raw >= 0 else -int(-raw + 0.5)
    return {"score": score, "n": len(nums), "promoters": p, "passives": len(nums) - p - d, "detractors": d,
            "promoters_pct": round(p * 100 / len(nums)), "detractors_pct": round(d * 100 / len(nums))}


def _pct(n: int, total: int) -> int:
    return round(n * 100 / total) if total else 0


def _question_stats(q: SurveyQuestion, got: list[SurveyAnswer]) -> dict:
    base = {**_question_view(q, "en"), "answered": len(got)}
    if q.kind in ("rating", "enps"):
        nums = [a.number for a in got if a.number is not None]
        lo, hi = (1, 5) if q.kind == "rating" else (0, 10)
        base["spread"] = [{"value": v, "label": RATING_LABEL.get(v) if q.kind == "rating" else str(v),
                           "count": nums.count(v), "pct": _pct(nums.count(v), len(nums))} for v in range(lo, hi + 1)]
        base["average"] = round(sum(nums) / len(nums), 2) if nums else None
        if q.kind == "rating":
            base["favourable_pct"] = _pct(sum(1 for x in nums if x >= 4), len(nums)) if nums else None
        else:
            base["enps"] = enps_of(nums)
    elif q.kind in ("single", "multi"):
        chosen = [k for a in got for k in (a.choices or [])]
        base["spread"] = [{"value": o.get("key"), "label": pick(o.get("text"), "en"), "count": chosen.count(o.get("key")),
                           "pct": _pct(chosen.count(o.get("key")), len(got))} for o in q.options or []]
    else:
        base["comment_count"] = sum(1 for a in got if a.text)
    return base


def _group_value(q: SurveyQuestion, nums: list[int]):
    if q.kind == "enps":
        e = enps_of(nums)
        return e["score"] if e else None
    return round(sum(nums) / len(nums), 2) if nums else None


def _slices(db: Session, s: Survey, responses: list[SurveyResponse], by_resp: dict) -> dict:
    """Each rating / eNPS question by department, site and worker type. Anonymous: a group of fewer than 5 is hidden,
    and so is the next smallest if the hidden ones add up to fewer than 5 (no working a group out by subtraction);
    a group's value from fewer than 5 answers to that question is left out too."""
    from app.models.location import Location
    loc_ids = {r.location_id for r in responses if r.location_id}
    names = {loc.id: loc.name for loc in db.query(Location).filter(Location.id.in_(loc_ids or [-1]))}
    dims = {"department": lambda r: r.department or "No department",
            "location": lambda r: names.get(r.location_id) or "No site",
            "worker_type": lambda r: "Shop floor" if r.worker_type == "worker" else "Staff"}
    numeric = [q for q in s.questions if q.kind in ("rating", "enps")]
    out = {}
    for dim, key in dims.items():
        groups: dict[str, list] = {}
        for r in responses:
            groups.setdefault(key(r), []).append(r)
        hidden = {k for k, v in groups.items() if len(v) < MIN_GROUP} if s.anonymous else set()
        while s.anonymous and hidden and sum(len(groups[k]) for k in hidden) < MIN_GROUP and len(hidden) < len(groups):
            hidden.add(min((k for k in groups if k not in hidden), key=lambda k: (len(groups[k]), k)))
        rows = []
        for label in sorted(groups):
            if label in hidden:
                rows.append({"label": label, "hidden": True, "note": HIDDEN, "count": None, "values": {}})
                continue
            values = {}
            for q in numeric:
                nums = [by_resp[r.id][q.id].number for r in groups[label]
                        if q.id in by_resp[r.id] and by_resp[r.id][q.id].number is not None]
                values[str(q.id)] = None if (s.anonymous and len(nums) < MIN_GROUP) else _group_value(q, nums)
            rows.append({"label": label, "hidden": False, "note": None, "count": len(groups[label]), "values": values})
        out[dim] = rows
    return out


def _display(q: SurveyQuestion, a: SurveyAnswer | None) -> str:
    if a is None:
        return ""
    if q.kind in ("rating", "enps"):
        return "" if a.number is None else str(a.number)
    if q.kind in ("single", "multi"):
        texts = {o.get("key"): pick(o.get("text"), "en") for o in q.options or []}
        return ", ".join(texts.get(k, k) for k in a.choices or [])
    return a.text or ""


def _enps_question(s: Survey) -> SurveyQuestion | None:
    return next((q for q in s.questions if q.kind == "enps"), None)


def trend(db: Session, s: Survey) -> list[dict]:
    """The rounds of a repeating survey: answers, the response rate and the eNPS (hidden under 5)."""
    sid = s.series_id or s.id
    rounds = (db.query(Survey).filter(Survey.series_id == sid, Survey.status.in_(("open", "closed")))
              .order_by(Survey.round_no, Survey.id).all())
    if s not in rounds and s.status in ("open", "closed"):
        rounds.append(s)
    counts = _counts(db, [r.id for r in rounds])
    out = []
    for r in rounds:
        resp = _responses(db, r)
        invited, answered = counts.get(r.id, (0, 0))
        hidden = r.anonymous and len(resp) < MIN_GROUP
        e = None
        q = _enps_question(r)
        if q is not None and not hidden:
            by = _answers(db, r, {x.id for x in resp})
            e = enps_of([by[x.id][q.id].number for x in resp if q.id in by[x.id]])
            if e and r.anonymous and e["n"] < MIN_GROUP:
                e = None
        out.append({"id": r.id, "round_no": r.round_no, "opens_on": _iso(r.opens_on), "closes_on": _iso(r.closes_on),
                    "status": r.status, "answers": None if hidden else len(resp), "rate": _rate(invited, answered),
                    "hidden": hidden, "enps": e["score"] if e else None})
    return out


def results(db: Session, s: Survey) -> dict:
    responses = _responses(db, s)
    invited, answered = _counts(db, [s.id]).get(s.id, (0, 0))
    n = len(responses)
    hidden = s.anonymous and n < MIN_GROUP
    out = {"survey": admin_view(db, s), "invited": invited, "answered": answered, "rate": _rate(invited, answered),
           "answers": None if hidden else n, "hidden": hidden, "note": HIDDEN if hidden else None, "min_group": MIN_GROUP,
           "anonymous": s.anonymous, "questions": [], "enps": None, "slices": {}, "comments": [], "people": [],
           "trend": trend(db, s), "summary": s.summary, "summary_at": _iso(s.summary_at), "shared_at": _iso(s.shared_at)}
    if hidden:
        return out
    by_resp = _answers(db, s, {r.id for r in responses})
    for q in s.questions:
        got = [by_resp[r.id][q.id] for r in responses if q.id in by_resp[r.id]]
        st = _question_stats(q, got)
        if s.anonymous and q.kind != "text" and len(got) < MIN_GROUP:
            st = {**_question_view(q, "en"), "answered": None, "hidden": True, "note": HIDDEN}
        out["questions"].append(st)
    eq = _enps_question(s)
    if eq is not None:
        e = enps_of([by_resp[r.id][eq.id].number for r in responses if eq.id in by_resp[r.id]])
        out["enps"] = e if (e and (not s.anonymous or e["n"] >= MIN_GROUP)) else None
    out["slices"] = _slices(db, s, responses, by_resp)
    texts = {q.id: q for q in s.questions if q.kind == "text"}
    comments = []
    for r in responses:
        for qid, q in texts.items():
            a = by_resp[r.id].get(qid)
            if a is not None and a.text:
                c = {"question_id": qid, "question": pick(q.text, "en"), "text": a.text}
                if not s.anonymous:
                    c["person"] = _person(r.respondent)
                comments.append(c)
    # Anonymous: in no particular order (sorted by the words, never by when or who)
    comments.sort(key=lambda c: (c["question_id"], c["text"].casefold()))
    out["comments"] = comments
    if not s.anonymous:
        people = []
        for r in responses:
            people.append({"person": _person(r.respondent), "submitted_on": _iso(r.submitted_on),
                           "answers": {str(q.id): _display(q, by_resp[r.id].get(q.id)) for q in s.questions}})
        people.sort(key=lambda p: ((p["person"] or {}).get("name") or "").casefold())
        out["people"] = people
    return out


def _all_comments(db: Session, s: Survey) -> list[str]:
    responses = _responses(db, s)
    by = _answers(db, s, {r.id for r in responses})
    texts = {q.id for q in s.questions if q.kind == "text"}
    out = [a.text for r in responses for qid, a in by[r.id].items() if qid in texts and a.text]
    return sorted(out, key=str.casefold)


# ─────────────────────────────────────────────────────────────── the AI summary, the feed

def ai_summary(db: Session, hr: Employee, s: Survey) -> str:
    """Themes and the overall tone of the comments, from the Ollama model; HR edits it before saving."""
    from app.services import ai_model, llm_service
    if s.anonymous and len(_responses(db, s)) < MIN_GROUP:
        raise HTTPException(409, HIDDEN)
    comments = _all_comments(db, s)
    if not comments:
        raise HTTPException(409, "There are no comments to summarise")
    lines = [f"Survey: {s.title}", f"Comments ({len(comments)}):"] + [f"- {c[:500].replace(chr(10), ' ')}" for c in comments[:300]]
    system = ("You summarise employee survey comments for HR at a factory or office. The comments are anonymous: never "
              "guess who wrote one, and do not repeat names, phone numbers or other personal details. Base the summary "
              "ONLY on the comments given; do not invent. Comments may be in English, Hindi or Arabic: write in English. "
              "Plain text, no markdown symbols. First a line 'Themes:' then 3 to 6 lines, each '- <theme>: <one sentence>, "
              "<about how many comments>'. Then a line 'Tone: <positive / mixed / negative>: <one sentence>'. "
              "Under 200 words.")
    try:
        resp = llm_service.complete(db, messages=[{"role": "system", "content": system},
                                                  {"role": "user", "content": "\n".join(lines)}],
                                    temperature=0.3, max_tokens=600)
        text = (resp.choices[0].message.content or "").strip()
    except ai_model.AIUnavailable as e:
        raise HTTPException(503, str(e)) from None
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001  (the AI's failure, in words)
        raise HTTPException(502, ai_model.describe_error(e)) from None
    if not text:
        raise HTTPException(502, "The AI model returned an empty summary. Please try again.")
    return text.replace("**", "").replace("##", "")


def save_summary(db: Session, hr: Employee, s: Survey, text: str | None, request=None) -> Survey:
    text = (text or "").strip()
    if len(text) > 4000:
        raise _err("text", "Up to 4000 characters")
    s.summary = text or None
    s.summary_by, s.summary_at = hr.id, datetime.utcnow()
    db.commit()
    _audit(db, "survey_summary_saved", hr.id, {"title": s.title, "length": len(text)}, request=request, sid=s.id)
    return s


def share_text(db: Session, s: Survey) -> str:
    invited, answered = _counts(db, [s.id]).get(s.id, (0, 0))
    parts = [f"{s.title}: thank you! {answered} of {invited} answered ({_rate(invited, answered) or 0}%)."]
    q = _enps_question(s)
    if q is not None:
        res = _responses(db, s)
        by = _answers(db, s, {r.id for r in res})
        e = enps_of([by[r.id][q.id].number for r in res if q.id in by[r.id]])
        if e and (not s.anonymous or e["n"] >= MIN_GROUP):
            parts.append(f"Our eNPS is {e['score']}.")
    if s.summary:
        parts.append("\n\n" + s.summary)
    return " ".join(parts).replace(" \n\n", "\n\n")


def share(db: Session, hr: Employee, s: Survey, text: str | None = None, request=None) -> dict:
    """A short results post to the feed (16 B). Only with 5 answers or more (anonymous)."""
    if s.status == "draft":
        raise HTTPException(409, "Open the survey first")
    if s.anonymous and len(_responses(db, s)) < MIN_GROUP:
        raise HTTPException(409, HIDDEN)
    body = (text or "").strip() or share_text(db, s)
    if len(body) > 4000:
        raise _err("text", "Up to 4000 characters")
    try:
        from app.services import feed
        post = feed.create_post(db, hr, "survey_result", body, audience=None, ref={"survey_id": s.id})
    except (ImportError, AttributeError):
        raise HTTPException(409, "The feed is not available") from None
    s.shared_at = datetime.utcnow()
    db.commit()
    _audit(db, "survey_shared", hr.id, {"title": s.title}, request=request, sid=s.id)
    return {"shared": True, "post_id": getattr(post, "id", None) if not isinstance(post, dict) else post.get("id"),
            "text": body}


# ─────────────────────────────────────────────────────────────── the daily job

def _once(db: Session, kind: str, item_id: int, level: int) -> bool:
    from app.models.workflow import ApprovalReminder
    if db.query(ApprovalReminder.id).filter(ApprovalReminder.kind == kind, ApprovalReminder.item_id == item_id,
                                            ApprovalReminder.level == level).first():
        return False
    db.add(ApprovalReminder(kind=kind, item_id=item_id, level=level))
    db.flush()
    return True


def _reminder_level(s: Survey, today: date) -> int | None:
    """2: the day before it closes (or its last day, if the job missed that); 1: 3 days after it opened."""
    if not s.closes_on or today > s.closes_on:
        return None
    if today >= s.closes_on - timedelta(days=1):
        return 2
    if s.opens_on and today >= s.opens_on + timedelta(days=REMIND_AFTER_DAYS):
        return 1
    return None


def run_daily(db: Session, today: date | None = None) -> dict:
    today = today or date.today()
    out = {"closed": 0, "next_rounds": 0, "opened": 0, "reminders": 0}
    for s in db.query(Survey).filter(Survey.status.in_(LIVE), Survey.closes_on < today).all():
        if close_survey(db, s, today=today) is not None:
            out["next_rounds"] += 1
        out["closed"] += 1
    for s in db.query(Survey).filter(Survey.status == "scheduled", Survey.opens_on <= today).all():
        if s.closes_on and s.closes_on < today:
            continue
        _start(db, s, today)
        out["opened"] += 1
    for s in db.query(Survey).filter(Survey.status == "open").all():
        lvl = _reminder_level(s, today)
        if lvl is None:
            continue
        for inv in (db.query(SurveyInvite).filter(SurveyInvite.survey_id == s.id, SurveyInvite.answered == False)  # noqa: E712
                    .order_by(SurveyInvite.id)):
            e = inv.employee
            if e is None or not e.is_active:
                continue
            if _once(db, "survey", inv.id, lvl):
                _tell(db, s, e, reminder=True)
                out["reminders"] += 1
    db.commit()
    return out


# ─────────────────────────────────────────────────────────────── the Excel report (the same rule of 5)

def export(db: Session, s: Survey) -> bytes:
    from app.services.excel import Book
    r = results(db, s)
    book = Book()
    enps = r["enps"]["score"] if r.get("enps") else ("Fewer than 5 answers" if r["hidden"] else "")
    summary_rows = [["Survey", s.title], ["Round", s.round_no], ["Anonymous", "Yes" if s.anonymous else "No (named)"],
                    ["Opens", _iso(s.opens_on)], ["Closes", _iso(s.closes_on)], ["Invited", r["invited"]],
                    ["Answered", r["answered"]], ["Response rate %", r["rate"]], ["eNPS", enps]]
    if r["hidden"]:
        summary_rows.append(["Results", "Fewer than 5 answers: hidden to keep the answers anonymous"])
    book.sheet("Summary", ["", ""], summary_rows, note=f"{s.title}: groups with fewer than {MIN_GROUP} answers are hidden")
    if r["hidden"]:
        return book.bytes()
    qrows = []
    for i, q in enumerate(r["questions"], 1):
        if q.get("hidden"):
            qrows.append([i, q["text"], q["kind_label"], HIDDEN, "", "", "", ""])
            continue
        avg = q.get("average")
        if q["kind"] == "text":
            qrows.append([i, q["text"], q["kind_label"], q["answered"], "", "", q.get("comment_count"), ""])
            continue
        for sp in q.get("spread") or []:
            qrows.append([i, q["text"], q["kind_label"], q["answered"], avg if avg is not None else "", sp["label"],
                          sp["count"], sp["pct"]])
    book.sheet("Questions", ["#", "Question", "Type", "Answers", "Average", "Answer", "Count", "%"], qrows)
    numeric = [q for q in s.questions if q.kind in ("rating", "enps")]
    if numeric:
        heads = ["Breakdown", "Group", "Answers"] + [f"Q{q.position + 1}" + (" eNPS" if q.kind == "enps" else " average")
                                                     for q in numeric]
        dim_label = {"department": "Department", "location": "Site", "worker_type": "Worker type"}
        srows = []
        for dim, groups in r["slices"].items():
            for g in groups:
                if g["hidden"]:
                    srows.append([dim_label[dim], g["label"], HIDDEN] + ["" for _ in numeric])
                else:
                    srows.append([dim_label[dim], g["label"], g["count"]]
                                 + [("" if g["values"].get(str(q.id)) is None else g["values"][str(q.id)]) for q in numeric])
        book.sheet("By group", heads, srows)
    if r["comments"]:
        if s.anonymous:
            book.sheet("Comments", ["Question", "Comment"], [[c["question"], c["text"]] for c in r["comments"]])
        else:
            book.sheet("Comments", ["Name", "Code", "Question", "Comment"],
                       [[(c.get("person") or {}).get("name"), (c.get("person") or {}).get("employee_code"), c["question"],
                         c["text"]] for c in r["comments"]])
    if not s.anonymous and r["people"]:
        book.sheet("Answers", ["Name", "Code", "Department", "Answered on"] + [f"Q{q.position + 1}" for q in s.questions],
                   [[(p["person"] or {}).get("name"), (p["person"] or {}).get("employee_code"),
                     (p["person"] or {}).get("department"), p["submitted_on"]]
                    + [p["answers"].get(str(q.id), "") for q in s.questions] for p in r["people"]])
    if s.summary:
        book.sheet("Summary of comments", ["Summary"], [[line] for line in s.summary.splitlines() if line.strip()])
    return book.bytes()
