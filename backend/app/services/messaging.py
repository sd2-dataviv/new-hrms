"""
WhatsApp / SMS to employees (Phase 7 B).

  notify_employee(db, employee, event, **params)   the one call the app makes
  settings_of / save_settings                      provider, channel, events on/off, template names
  deliver                                          send one queued message through the provider

Who gets a message: an employee with a phone number who said yes to WhatsApp /
SMS messages (whatsapp_opt_in), for an event HR has turned on. The text is in
the employee's language (en / hi / ar).

Providers:
  test     nothing leaves the server: the message is recorded with status "test"
           (the default, until the client's account is set up)
  meta     WhatsApp Cloud API: an approved template per event (and language),
           its {{1}}, {{2}}... filled with the event's values in EVENT_PARAMS order
  twilio   SMS (plain text) or WhatsApp through Twilio
  off      nothing is sent or recorded

Roadmap 23: SMS can go another way than WhatsApp ("sms_via"):
  provider  the main provider (Twilio) sends SMS too (as before)
  android   an Android phone running the open source "SMS Gateway for Android" (capcom6) sends
            SMS from its own SIM: POST <phone>/messages with Basic auth (the app's local server,
            or its cloud server); its state is read back later (refresh_android)
  off       no SMS
"test" still records everything and sends nothing, whatever "sms_via" says.

Business-initiated WhatsApp messages must use templates approved by Meta in the
client's WhatsApp Business account: create one per event and language there,
with the parameters in EVENT_PARAMS order, and put its name on the Messaging page.
"""
import json
import re
import threading
from datetime import datetime

import httpx
from sqlalchemy.orm import Session

from app.core.langs import LANGS
from app.models.app_setting import AppSetting
from app.models.employee import Employee
from app.models.messaging import MessageLog
from app.services import secretbox

KEY, META_TOKEN, TWILIO_TOKEN = "messaging", "messaging_meta_token", "messaging_twilio_token"
ANDROID_PASSWORD = "messaging_android_password"               # roadmap 23: the SMS phone's app password
INDIA_KEY = "messaging_india_key"                             # roadmap 24: the Indian SMS aggregator's key
PROVIDERS = ("off", "test", "meta", "twilio")
CHANNELS = ("whatsapp", "sms")
TIMEOUT = httpx.Timeout(15.0, connect=5.0)

# The values each event's text (and WhatsApp template) takes, in order
EVENT_PARAMS = {
    "payslip_ready":       ["name", "month", "net"],
    "salary_paid":         ["name", "amount", "date"],      # 26 A: a payout credited
    "certificate_ready":   ["name", "form", "year"],        # 26 C: Form 130 / Form 16 published
    "advance_approved":    ["name", "amount"],              # 28 I: a salary advance
    "advance_rejected":    ["name", "amount", "reason"],
    "advance_paid":        ["name", "amount", "date"],
    "leave_approved":      ["name", "kind", "dates"],
    "leave_rejected":      ["name", "kind", "dates"],
    "overtime_approved":   ["name", "hours", "date"],
    "overtime_rejected":   ["name", "hours", "date"],
    "correction_approved": ["name", "date"],
    "correction_rejected": ["name", "date"],
    "shift_changed":       ["name", "shift", "from"],
    "hr_message":          ["name", "message"],          # Phase 11 A: journeys / automations
    "offer_sent":          ["name", "company", "link"],  # Phase 11 B: to a candidate
    "candidate_otp":       ["name", "code"],             # Phase 11 B: the code to open their link
    "applicant_otp":       ["name", "code"],             # 29 D: a job applicant confirms their number
    "preboarding_link":    ["name", "link"],             # Phase 11 C
    "preboarding_fix":     ["name", "part", "note"],
    "appointment_ready":   ["name", "link"],
    "sign_request":        ["name", "company", "doc", "link"],   # 28 R: a document to sign
    "sign_code":           ["name", "code"],
    "sign_reminder":       ["name", "doc", "link"],
    "sign_done":           ["name", "doc", "link"],
    "gate_pass_approved":  ["name", "times"],            # 33: the gate
    "gate_pass_rejected":  ["name", "times"],
    "visitor_at_gate":     ["name", "visitor"],          # to the host
    "visitor_invite":      ["name", "company", "date", "code"],   # to an invited visitor
    "training_due":        ["name", "course", "date", "link"],    # 34 J: a course to finish
    "login_code":          ["code"],                     # roadmap 17: sign in with a code
    "reset_code":          ["code"],                     # roadmap 17: forgot password
    "test":                ["name"],
}
EVENTS = [e for e in EVENT_PARAMS if e != "test"]
EVENT_LABELS = {"payslip_ready": "Payslip is final", "salary_paid": "Salary credited (paid by the company)", "certificate_ready": "TDS certificate ready (Form 130 / Form 16)", "advance_approved": "Salary advance approved", "advance_rejected": "Salary advance not approved", "advance_paid": "Salary advance paid", "leave_approved": "Leave approved", "leave_rejected": "Leave rejected",
                "overtime_approved": "Overtime approved", "overtime_rejected": "Overtime rejected",
                "correction_approved": "Attendance correction approved",
                "correction_rejected": "Attendance correction rejected", "shift_changed": "Shift changed",
                "hr_message": "A message from HR (journeys and automations)",
                "offer_sent": "Offer letter link (to a candidate)", "candidate_otp": "One-time code (to a candidate)", "applicant_otp": "One-time code (to a job applicant)",
                "preboarding_link": "Pre-boarding link (to a candidate)",
                "preboarding_fix": "Pre-boarding: something to fix (to a candidate)",
                "appointment_ready": "Appointment letter to sign (to a candidate)",
                "sign_request": "A document to sign (NDA, contract, agreement)",
                "sign_code": "One-time code to sign a document (always sent)",
                "sign_reminder": "Reminder: a document to sign", "sign_done": "A document signed by everyone",
                "gate_pass_approved": "Gate pass approved", "gate_pass_rejected": "Gate pass not approved",
                "visitor_at_gate": "A visitor at the gate (to the host)",
                "visitor_invite": "Visitor invitation with a gate code (to the visitor)",
                "training_due": "Training to finish (assigned, due, overdue, renewal)",
                "login_code": "Sign-in code (asked for by the person; always sent)",
                "reset_code": "Password reset code (asked for by the person; always sent)"}
# Sent whatever the event switches (and the person's WhatsApp opt-in) say: they asked for it.
# The code is never logged in clear (except with the "test" provider).
ALWAYS = ("candidate_otp", "applicant_otp", "sign_code", "login_code", "reset_code")
# Meta WhatsApp: these go as "Authentication" templates with a "Copy code" button (the code as its parameter)
META_AUTH_EVENTS = ("login_code", "reset_code")

# Hindi and Arabic to be checked by a native speaker
TEXTS = {
    "en": {
        "payslip_ready": "Hello {name}, your payslip for {month} is ready. Net pay: {net}.",
        "salary_paid": "Hello {name}, {amount} has been credited to your bank account on {date}.",
        "certificate_ready": "Hello {name}, your {form} (TDS certificate) for {year} is ready in My Tax.",
        "advance_approved": "Hello {name}, your salary advance of {amount} is approved. It will be paid soon.",
        "advance_rejected": "Hello {name}, your salary advance of {amount} was not approved: {reason}.",
        "advance_paid": "Hello {name}, your salary advance of {amount} was paid on {date}. It is recovered from this month's salary.",
        "leave_approved": "Hello {name}, your {kind} leave ({dates}) is approved.",
        "leave_rejected": "Hello {name}, your {kind} leave ({dates}) was not approved.",
        "overtime_approved": "Hello {name}, your {hours} h overtime on {date} is approved.",
        "overtime_rejected": "Hello {name}, your {hours} h overtime on {date} was not approved.",
        "correction_approved": "Hello {name}, your attendance correction for {date} is approved.",
        "correction_rejected": "Hello {name}, your attendance correction for {date} was not approved.",
        "shift_changed": "Hello {name}, from {from} your shift is {shift}.",
        "hr_message": "Hello {name}, {message}",
        "offer_sent": "Hello {name}, {company} has sent you an offer letter. Open it here: {link}",
        "candidate_otp": "{code} is your code to open your letter. It works for 10 minutes. Do not share it.",
        "applicant_otp": "{code} is your code to apply for the job. It works for 10 minutes. Do not share it.",
        "preboarding_link": "Hello {name}, welcome! Before you join, please fill in your details, bank account, documents and face photos here: {link}",
        "preboarding_fix": "Hello {name}, HR checked your joining details. Please correct \"{part}\": {note}",
        "appointment_ready": "Hello {name}, your appointment letter is ready to sign: {link}",
        "sign_request": "Hello {name}, {company} has sent you \"{doc}\" to sign. Open it here: {link}",
        "sign_code": "{code} is your code to open the document to sign. It works for 10 minutes. Do not share it.",
        "sign_reminder": "Hello {name}, a reminder: \"{doc}\" is waiting for your signature: {link}",
        "sign_done": "Hello {name}, \"{doc}\" is signed by everyone. Your copy: {link}",
        "gate_pass_approved": "Hello {name}, your gate pass for {times} is approved. Show it at the gate.",
        "gate_pass_rejected": "Hello {name}, your gate pass for {times} was not approved.",
        "visitor_at_gate": "Hello {name}, {visitor} is at the gate to see you. Allow or say not now in the app, or reply here and choose 'Waiting for you'.",
        "visitor_invite": "Hello {name}, {company} expects you on {date}. Show this code at the gate: {code}",
        "training_due": "Hello {name}, please finish your training \"{course}\" (due {date}): {link}",
        "login_code": "{code} is your code to sign in. It works for 5 minutes. Do not share it with anyone.",
        "reset_code": "{code} is your code to set a new password. It works for 5 minutes. Do not share it. If you did not ask for it, tell HR.",
        "test": "Hello {name}, this is a test message from the HRMS.",
    },
    "hi": {
        "payslip_ready": "नमस्ते {name}, {month} की आपकी वेतन पर्ची तैयार है। हाथ में वेतन: {net}।",
        "salary_paid": "नमस्ते {name}, {date} को आपके बैंक खाते में {amount} जमा कर दिए गए हैं।",
        "certificate_ready": "नमस्ते {name}, {year} का आपका {form} (TDS प्रमाणपत्र) My Tax में तैयार है।",
        "advance_approved": "नमस्ते {name}, आपका {amount} का सैलरी एडवांस मंज़ूर हो गया है। यह जल्द ही दिया जाएगा।",
        "advance_rejected": "नमस्ते {name}, आपका {amount} का सैलरी एडवांस मंज़ूर नहीं हुआ: {reason}।",
        "advance_paid": "नमस्ते {name}, आपका {amount} का सैलरी एडवांस {date} को दे दिया गया। यह इस महीने के वेतन से काटा जाएगा।",
        "leave_approved": "नमस्ते {name}, आपकी {kind} छुट्टी ({dates}) मंज़ूर हो गई है।",
        "leave_rejected": "नमस्ते {name}, आपकी {kind} छुट्टी ({dates}) मंज़ूर नहीं हुई।",
        "overtime_approved": "नमस्ते {name}, {date} का आपका {hours} घंटे का ओवरटाइम मंज़ूर हो गया है।",
        "overtime_rejected": "नमस्ते {name}, {date} का आपका {hours} घंटे का ओवरटाइम मंज़ूर नहीं हुआ।",
        "correction_approved": "नमस्ते {name}, {date} की हाज़िरी में आपका सुधार मंज़ूर हो गया है।",
        "correction_rejected": "नमस्ते {name}, {date} की हाज़िरी में आपका सुधार मंज़ूर नहीं हुआ।",
        "shift_changed": "नमस्ते {name}, {from} से आपकी शिफ़्ट {shift} है।",
        "hr_message": "नमस्ते {name}, {message}",
        "offer_sent": "नमस्ते {name}, {company} ने आपको नौकरी का प्रस्ताव पत्र भेजा है। यहाँ खोलें: {link}",
        "candidate_otp": "{code} आपका पत्र खोलने का कोड है। यह 10 मिनट चलेगा। किसी को न बताएँ।",
        "applicant_otp": "{code} नौकरी के आवेदन का आपका कोड है। यह 10 मिनट चलेगा। किसी को न बताएँ।",
        "preboarding_link": "नमस्ते {name}, स्वागत है! जॉइन करने से पहले अपनी जानकारी, बैंक खाता, दस्तावेज़ और चेहरे की फ़ोटो यहाँ भरें: {link}",
        "preboarding_fix": "नमस्ते {name}, HR ने आपकी जानकारी देखी। कृपया \"{part}\" ठीक करें: {note}",
        "appointment_ready": "नमस्ते {name}, आपका नियुक्ति पत्र साइन करने के लिए तैयार है: {link}",
        "sign_request": "नमस्ते {name}, {company} ने आपको \"{doc}\" साइन करने के लिए भेजा है। यहाँ खोलें: {link}",
        "sign_code": "{code} दस्तावेज़ साइन करने के लिए खोलने का कोड है। यह 10 मिनट चलेगा। किसी को न बताएँ।",
        "sign_reminder": "नमस्ते {name}, याद दिला रहे हैं: \"{doc}\" आपके साइन का इंतज़ार कर रहा है: {link}",
        "sign_done": "नमस्ते {name}, \"{doc}\" पर सबने साइन कर दिया है। आपकी कॉपी: {link}",
        "gate_pass_approved": "नमस्ते {name}, {times} का आपका गेट पास मंज़ूर हो गया है। गेट पर दिखाएँ।",
        "gate_pass_rejected": "नमस्ते {name}, {times} का आपका गेट पास मंज़ूर नहीं हुआ।",
        "visitor_at_gate": "नमस्ते {name}, {visitor} आपसे मिलने गेट पर हैं। ऐप में अनुमति दें या मना करें, या यहाँ जवाब देकर 'आपकी मंज़ूरी के लिए' चुनें।",
        "visitor_invite": "नमस्ते {name}, {company} {date} को आपका इंतज़ार करेगी। गेट पर यह कोड दिखाएँ: {code}",
        "training_due": "नमस्ते {name}, कृपया अपनी ट्रेनिंग \"{course}\" पूरी करें (आख़िरी तारीख़ {date}): {link}",
        "login_code": "{code} आपका साइन इन कोड है। यह 5 मिनट चलेगा। किसी को न बताएँ।",
        "reset_code": "{code} आपका नया पासवर्ड बनाने का कोड है। यह 5 मिनट चलेगा। किसी को न बताएँ। अगर आपने यह नहीं माँगा, तो HR को बताएँ।",
        "test": "नमस्ते {name}, यह HRMS का एक टेस्ट संदेश है।",
    },
    "ar": {
        "payslip_ready": "مرحباً {name}، قسيمة راتبك لشهر {month} جاهزة. صافي الراتب: {net}.",
        "salary_paid": "مرحباً {name}، تم إيداع {amount} في حسابك البنكي بتاريخ {date}.",
        "certificate_ready": "مرحباً {name}، شهادة خصم الضريبة {form} لعام {year} جاهزة في My Tax.",
        "advance_approved": "مرحباً {name}، تمت الموافقة على سلفة الراتب بمبلغ {amount}. سيتم دفعها قريباً.",
        "advance_rejected": "مرحباً {name}، لم تتم الموافقة على سلفة الراتب بمبلغ {amount}: {reason}.",
        "advance_paid": "مرحباً {name}، تم دفع سلفة الراتب بمبلغ {amount} بتاريخ {date}. ستُخصم من راتب هذا الشهر.",
        "leave_approved": "مرحباً {name}، تمت الموافقة على إجازتك ({kind}) بتاريخ {dates}.",
        "leave_rejected": "مرحباً {name}، لم تتم الموافقة على إجازتك ({kind}) بتاريخ {dates}.",
        "overtime_approved": "مرحباً {name}، تمت الموافقة على عملك الإضافي يوم {date} (عدد الساعات: {hours}).",
        "overtime_rejected": "مرحباً {name}، لم تتم الموافقة على عملك الإضافي يوم {date} (عدد الساعات: {hours}).",
        "correction_approved": "مرحباً {name}، تمت الموافقة على تصحيح حضورك ليوم {date}.",
        "correction_rejected": "مرحباً {name}، لم تتم الموافقة على تصحيح حضورك ليوم {date}.",
        "shift_changed": "مرحباً {name}، ورديتك اعتباراً من {from} هي {shift}.",
        "hr_message": "مرحباً {name}، {message}",
        "offer_sent": "مرحباً {name}، أرسلت لك {company} خطاب عرض عمل. افتحه من هنا: {link}",
        "candidate_otp": "{code} هو رمز فتح خطابك. صالح لمدة 10 دقائق. لا تشاركه مع أحد.",
        "applicant_otp": "{code} هو رمز التقديم على الوظيفة. صالح لمدة 10 دقائق. لا تشاركه مع أحد.",
        "preboarding_link": "مرحباً {name}، أهلاً بك! قبل الانضمام، يرجى إدخال بياناتك وحسابك البنكي ومستنداتك وصور وجهك هنا: {link}",
        "preboarding_fix": "مرحباً {name}، راجعت الموارد البشرية بياناتك. يرجى تصحيح \"{part}\": {note}",
        "appointment_ready": "مرحباً {name}، خطاب التعيين جاهز للتوقيع: {link}",
        "sign_request": "مرحباً {name}، أرسلت لك {company} \"{doc}\" للتوقيع. افتحه من هنا: {link}",
        "sign_code": "{code} هو رمز فتح المستند للتوقيع. صالح لمدة 10 دقائق. لا تشاركه مع أحد.",
        "sign_reminder": "مرحباً {name}، تذكير: \"{doc}\" بانتظار توقيعك: {link}",
        "sign_done": "مرحباً {name}، تم توقيع \"{doc}\" من الجميع. نسختك: {link}",
        "gate_pass_approved": "مرحباً {name}، تمت الموافقة على تصريح الخروج الخاص بك ({times}). أظهره عند البوابة.",
        "gate_pass_rejected": "مرحباً {name}، لم تتم الموافقة على تصريح الخروج الخاص بك ({times}).",
        "visitor_at_gate": "مرحباً {name}، {visitor} عند البوابة لمقابلتك. اسمح له أو اعتذر في التطبيق، أو ردّ هنا واختر 'بانتظار موافقتك'.",
        "visitor_invite": "مرحباً {name}، تنتظرك {company} يوم {date}. أظهر هذا الرمز عند البوابة: {code}",
        "training_due": "مرحباً {name}، يرجى إكمال تدريبك \"{course}\" (الموعد {date}): {link}",
        "login_code": "{code} هو رمز تسجيل الدخول. صالح لمدة 5 دقائق. لا تشاركه مع أحد.",
        "reset_code": "{code} هو رمز تعيين كلمة مرور جديدة. صالح لمدة 5 دقائق. لا تشاركه. إذا لم تطلبه، أخبر الموارد البشرية.",
        "test": "مرحباً {name}، هذه رسالة تجريبية من نظام الموارد البشرية.",
    },
    "mr": {
        "payslip_ready": "नमस्कार {name}, तुमची {month} ची पेस्लिप तयार आहे. हातात येणारा पगार: {net}.",
        "salary_paid": "नमस्कार {name}, {date} रोजी तुमच्या बँक खात्यात {amount} जमा झाले आहेत.",
        "certificate_ready": ("नमस्कार {name}, {year} साठी तुमचा {form} (TDS प्रमाणपत्र) \"माझा टॅक्स\" मध्ये "
                              "तयार आहे."),
        "advance_approved": "नमस्कार {name}, तुमचा {amount} चा पगार ॲडव्हान्स मंजूर झाला आहे. तो लवकरच दिला जाईल.",
        "advance_rejected": "नमस्कार {name}, तुमचा {amount} चा पगार ॲडव्हान्स मंजूर झाला नाही: {reason}.",
        "advance_paid": ("नमस्कार {name}, तुमचा {amount} चा पगार ॲडव्हान्स {date} रोजी दिला गेला. तो या "
                         "महिन्याच्या पगारातून कापला जाईल."),
        "leave_approved": "नमस्कार {name}, तुमची {kind} रजा ({dates}) मंजूर झाली आहे.",
        "leave_rejected": "नमस्कार {name}, तुमची {kind} रजा ({dates}) मंजूर झाली नाही.",
        "overtime_approved": "नमस्कार {name}, {date} रोजीचा तुमचा {hours} तासांचा ओव्हरटाइम मंजूर झाला आहे.",
        "overtime_rejected": "नमस्कार {name}, {date} रोजीचा तुमचा {hours} तासांचा ओव्हरटाइम मंजूर झाला नाही.",
        "correction_approved": "नमस्कार {name}, {date} साठी तुमची हजेरी दुरुस्ती मंजूर झाली आहे.",
        "correction_rejected": "नमस्कार {name}, {date} साठी तुमची हजेरी दुरुस्ती मंजूर झाली नाही.",
        "shift_changed": "नमस्कार {name}, {from} पासून तुमची शिफ्ट {shift} आहे.",
        "hr_message": "नमस्कार {name}, {message}",
        "offer_sent": "नमस्कार {name}, {company} ने तुम्हाला ऑफर लेटर पाठवले आहे. ते इथे उघडा: {link}",
        "candidate_otp": "तुमचे पत्र उघडण्यासाठी तुमचा कोड {code} आहे. तो 10 मिनिटे चालतो. तो कोणालाही सांगू नका.",
        "applicant_otp": "नोकरीसाठी अर्ज करण्याचा तुमचा कोड {code} आहे. तो 10 मिनिटे चालतो. तो कोणालाही सांगू नका.",
        "preboarding_link": ("नमस्कार {name}, स्वागत आहे! जॉइन होण्याआधी कृपया तुमची माहिती, बँक खाते, कागदपत्रे "
                             "आणि चेहऱ्याचे फोटो इथे भरा: {link}"),
        "preboarding_fix": "नमस्कार {name}, HR ने तुमची जॉइनिंगची माहिती तपासली. कृपया \"{part}\" दुरुस्त करा: {note}",
        "appointment_ready": "नमस्कार {name}, तुमचे नियुक्ती पत्र सहीसाठी तयार आहे: {link}",
        "sign_request": "नमस्कार {name}, {company} ने तुम्हाला \"{doc}\" सहीसाठी पाठवले आहे. ते इथे उघडा: {link}",
        "sign_code": "सहीचे कागदपत्र उघडण्यासाठी तुमचा कोड {code} आहे. तो 10 मिनिटे चालतो. तो कोणालाही सांगू नका.",
        "sign_reminder": "नमस्कार {name}, आठवण: \"{doc}\" तुमच्या सहीची वाट पाहत आहे: {link}",
        "sign_done": "नमस्कार {name}, \"{doc}\" वर सर्वांनी सही केली आहे. तुमची प्रत: {link}",
        "gate_pass_approved": "नमस्कार {name}, {times} साठी तुमचा गेट पास मंजूर झाला आहे. तो गेटवर दाखवा.",
        "gate_pass_rejected": "नमस्कार {name}, {times} साठी तुमचा गेट पास मंजूर झाला नाही.",
        "visitor_at_gate": ("नमस्कार {name}, {visitor} तुम्हाला भेटायला गेटवर आले आहेत. ॲपमध्ये \"येऊ द्या\" "
                            "किंवा \"आत्ता नको\" निवडा, किंवा इथे उत्तर देऊन 'तुमच्या मंजुरीसाठी' निवडा."),
        "visitor_invite": ("नमस्कार {name}, {company} मध्ये {date} रोजी तुमची वाट पाहत आहोत. हा कोड गेटवर दाखवा: "
                           "{code}"),
        "training_due": "नमस्कार {name}, कृपया तुमची ट्रेनिंग \"{course}\" पूर्ण करा (शेवटची तारीख {date}): {link}",
        "login_code": "साइन इन करण्यासाठी तुमचा कोड {code} आहे. तो 5 मिनिटे चालतो. तो कोणालाही सांगू नका.",
        "reset_code": ("नवीन पासवर्ड सेट करण्यासाठी तुमचा कोड {code} आहे. तो 5 मिनिटे चालतो. तो कोणालाही सांगू "
                       "नका. तुम्ही हा मागितला नसेल तर HR ला कळवा."),
        "test": "नमस्कार {name}, हा HRMS कडून आलेला टेस्ट मेसेज आहे.",
    },
    "ta": {
        "payslip_ready": "வணக்கம் {name}, {month} மாத உங்கள் பேஸ்லிப் தயார். நிகரச் சம்பளம்: {net}.",
        "salary_paid": "வணக்கம் {name}, {date} அன்று உங்கள் வங்கிக் கணக்கில் {amount} வரவு வைக்கப்பட்டது.",
        "certificate_ready": "வணக்கம் {name}, {year}-க்கான உங்கள் {form} (TDS சான்றிதழ்) என் வரி பகுதியில் தயார்.",
        "advance_approved": "வணக்கம் {name}, உங்கள் {amount} சம்பள முன்பணம் அனுமதிக்கப்பட்டது. விரைவில் வழங்கப்படும்.",
        "advance_rejected": "வணக்கம் {name}, உங்கள் {amount} சம்பள முன்பணம் அனுமதிக்கப்படவில்லை: {reason}.",
        "advance_paid": ("வணக்கம் {name}, உங்கள் {amount} சம்பள முன்பணம் {date} அன்று வழங்கப்பட்டது. இது இந்த மாத "
                         "சம்பளத்தில் பிடிக்கப்படும்."),
        "leave_approved": "வணக்கம் {name}, உங்கள் {kind} விடுப்பு ({dates}) அனுமதிக்கப்பட்டது.",
        "leave_rejected": "வணக்கம் {name}, உங்கள் {kind} விடுப்பு ({dates}) அனுமதிக்கப்படவில்லை.",
        "overtime_approved": "வணக்கம் {name}, {date} அன்று உங்கள் {hours} h ஓவர்டைம் அனுமதிக்கப்பட்டது.",
        "overtime_rejected": "வணக்கம் {name}, {date} அன்று உங்கள் {hours} h ஓவர்டைம் அனுமதிக்கப்படவில்லை.",
        "correction_approved": "வணக்கம் {name}, {date}-க்கான உங்கள் வருகைத் திருத்தம் அனுமதிக்கப்பட்டது.",
        "correction_rejected": "வணக்கம் {name}, {date}-க்கான உங்கள் வருகைத் திருத்தம் அனுமதிக்கப்படவில்லை.",
        "shift_changed": "வணக்கம் {name}, {from} முதல் உங்கள் ஷிஃப்ட் {shift}.",
        "hr_message": "வணக்கம் {name}, {message}",
        "offer_sent": "வணக்கம் {name}, {company} உங்களுக்கு ஆஃபர் கடிதம் அனுப்பியுள்ளது. இங்கே திறக்கவும்: {link}",
        "candidate_otp": ("{code} உங்கள் கடிதத்தைத் திறக்கும் கோடு. இது 10 நிமிடங்கள் வேலை செய்யும். யாருடனும் "
                          "பகிர வேண்டாம்."),
        "applicant_otp": ("{code} வேலைக்கு விண்ணப்பிக்கும் உங்கள் கோடு. இது 10 நிமிடங்கள் வேலை செய்யும். "
                          "யாருடனும் பகிர வேண்டாம்."),
        "preboarding_link": ("வணக்கம் {name}, வரவேற்கிறோம்! சேர்வதற்கு முன், உங்கள் விவரங்கள், வங்கிக் கணக்கு, "
                             "ஆவணங்கள், முகப் புகைப்படங்களை இங்கே நிரப்பவும்: {link}"),
        "preboarding_fix": ("வணக்கம் {name}, HR உங்கள் சேர்க்கை விவரங்களைச் சரிபார்த்தது. \"{part}\" "
                            "சரிசெய்யவும்: {note}"),
        "appointment_ready": "வணக்கம் {name}, உங்கள் நியமனக் கடிதம் கையொப்பமிடத் தயார்: {link}",
        "sign_request": ("வணக்கம் {name}, {company} உங்களுக்கு \"{doc}\" கையொப்பமிட அனுப்பியுள்ளது. இங்கே "
                         "திறக்கவும்: {link}"),
        "sign_code": ("{code} கையொப்பமிட வேண்டிய ஆவணத்தைத் திறக்கும் உங்கள் கோடு. இது 10 நிமிடங்கள் வேலை "
                      "செய்யும். யாருடனும் பகிர வேண்டாம்."),
        "sign_reminder": "வணக்கம் {name}, நினைவூட்டல்: \"{doc}\" உங்கள் கையொப்பத்துக்குக் காத்திருக்கிறது: {link}",
        "sign_done": "வணக்கம் {name}, \"{doc}\" எல்லோராலும் கையொப்பமிடப்பட்டது. உங்கள் நகல்: {link}",
        "gate_pass_approved": "வணக்கம் {name}, {times}-க்கான உங்கள் கேட் பாஸ் அனுமதிக்கப்பட்டது. கேட்டில் காட்டவும்.",
        "gate_pass_rejected": "வணக்கம் {name}, {times}-க்கான உங்கள் கேட் பாஸ் அனுமதிக்கப்படவில்லை.",
        "visitor_at_gate": ("வணக்கம் {name}, உங்களைப் பார்க்க {visitor} கேட்டில் உள்ளார். ஆப்பில் அனுமதி அல்லது "
                            "இப்போது வேண்டாம் என்று சொல்லுங்கள், அல்லது இங்கே பதில் அனுப்பி 'உங்கள் முடிவுக்கு' "
                            "தேர்ந்தெடுக்கவும்."),
        "visitor_invite": ("வணக்கம் {name}, {company} உங்களை {date} அன்று எதிர்பார்க்கிறது. கேட்டில் இந்தக் "
                           "கோடைக் காட்டவும்: {code}"),
        "training_due": "வணக்கம் {name}, உங்கள் பயிற்சி \"{course}\"-ஐ முடிக்கவும் (கெடு {date}): {link}",
        "login_code": "{code} உள்நுழைவதற்கான உங்கள் கோடு. இது 5 நிமிடங்கள் வேலை செய்யும். யாருடனும் பகிர வேண்டாம்.",
        "reset_code": ("{code} புதிய கடவுச்சொல் அமைப்பதற்கான உங்கள் கோடு. இது 5 நிமிடங்கள் வேலை செய்யும். "
                       "யாருடனும் பகிர வேண்டாம். நீங்கள் கேட்கவில்லை என்றால், HR-இடம் சொல்லுங்கள்."),
        "test": "வணக்கம் {name}, இது HRMS அனுப்பும் சோதனைச் செய்தி.",
    },
    "te": {
        "payslip_ready": "నమస్కారం {name}, {month} నెల మీ పేస్లిప్ సిద్ధంగా ఉంది. నికర జీతం: {net}.",
        "salary_paid": "నమస్కారం {name}, {date}న మీ బ్యాంక్ ఖాతాలో {amount} జమ అయింది.",
        "certificate_ready": "నమస్కారం {name}, {year} కోసం మీ {form} (TDS సర్టిఫికెట్) My Taxలో సిద్ధంగా ఉంది.",
        "advance_approved": "నమస్కారం {name}, మీ {amount} జీతం అడ్వాన్స్ ఆమోదించారు. త్వరలో చెల్లిస్తారు.",
        "advance_rejected": "నమస్కారం {name}, మీ {amount} జీతం అడ్వాన్స్ ఆమోదించలేదు: {reason}.",
        "advance_paid": ("నమస్కారం {name}, మీ {amount} జీతం అడ్వాన్స్ {date}న చెల్లించారు. దీన్ని ఈ నెల జీతం "
                         "నుండి తిరిగి తీసుకుంటారు."),
        "leave_approved": "నమస్కారం {name}, మీ {kind} సెలవు ({dates}) ఆమోదించారు.",
        "leave_rejected": "నమస్కారం {name}, మీ {kind} సెలవు ({dates}) ఆమోదించలేదు.",
        "overtime_approved": "నమస్కారం {name}, {date}న మీ {hours} గం. ఓవర్‌టైమ్ ఆమోదించారు.",
        "overtime_rejected": "నమస్కారం {name}, {date}న మీ {hours} గం. ఓవర్‌టైమ్ ఆమోదించలేదు.",
        "correction_approved": "నమస్కారం {name}, {date} కోసం మీ హాజరు సవరణ ఆమోదించారు.",
        "correction_rejected": "నమస్కారం {name}, {date} కోసం మీ హాజరు సవరణ ఆమోదించలేదు.",
        "shift_changed": "నమస్కారం {name}, {from} నుండి మీ షిఫ్ట్ {shift}.",
        "hr_message": "నమస్కారం {name}, {message}",
        "offer_sent": "నమస్కారం {name}, {company} మీకు ఆఫర్ లెటర్ పంపింది. ఇక్కడ తెరవండి: {link}",
        "candidate_otp": "మీ లెటర్ తెరవడానికి మీ కోడ్ {code}. ఇది 10 నిమిషాలు పనిచేస్తుంది. ఎవరికీ చెప్పకండి.",
        "applicant_otp": ("ఉద్యోగానికి దరఖాస్తు చేయడానికి మీ కోడ్ {code}. ఇది 10 నిమిషాలు పనిచేస్తుంది. ఎవరికీ "
                          "చెప్పకండి."),
        "preboarding_link": ("నమస్కారం {name}, స్వాగతం! చేరే ముందు, దయచేసి మీ వివరాలు, బ్యాంక్ ఖాతా, "
                             "డాక్యుమెంట్లు, ముఖం ఫోటోలు ఇక్కడ ఇవ్వండి: {link}"),
        "preboarding_fix": "నమస్కారం {name}, HR మీ చేరిక వివరాలు చూశారు. దయచేసి \"{part}\" సరిచేయండి: {note}",
        "appointment_ready": "నమస్కారం {name}, మీ అపాయింట్‌మెంట్ లెటర్ సంతకానికి సిద్ధంగా ఉంది: {link}",
        "sign_request": "నమస్కారం {name}, {company} మీకు సంతకం కోసం \"{doc}\" పంపింది. ఇక్కడ తెరవండి: {link}",
        "sign_code": ("సంతకం చేయాల్సిన డాక్యుమెంట్ తెరవడానికి మీ కోడ్ {code}. ఇది 10 నిమిషాలు పనిచేస్తుంది. "
                      "ఎవరికీ చెప్పకండి."),
        "sign_reminder": "నమస్కారం {name}, గుర్తు చేస్తున్నాం: \"{doc}\" మీ సంతకం కోసం వేచి ఉంది: {link}",
        "sign_done": "నమస్కారం {name}, \"{doc}\" పై అందరూ సంతకం చేశారు. మీ కాపీ: {link}",
        "gate_pass_approved": "నమస్కారం {name}, {times} కోసం మీ గేట్ పాస్ ఆమోదించారు. గేట్ దగ్గర చూపించండి.",
        "gate_pass_rejected": "నమస్కారం {name}, {times} కోసం మీ గేట్ పాస్ ఆమోదించలేదు.",
        "visitor_at_gate": ("నమస్కారం {name}, మిమ్మల్ని కలవడానికి {visitor} గేట్ దగ్గర ఉన్నారు. యాప్‌లో "
                            "అనుమతించండి లేదా ఇప్పుడు కాదు అని చెప్పండి, లేదా ఇక్కడ జవాబు ఇచ్చి 'మీ కోసం వేచి "
                            "ఉన్నవి' ఎంచుకోండి."),
        "visitor_invite": ("నమస్కారం {name}, {company} మీ కోసం {date}న ఎదురుచూస్తోంది. గేట్ దగ్గర ఈ కోడ్ "
                           "చూపించండి: {code}"),
        "training_due": "నమస్కారం {name}, దయచేసి మీ శిక్షణ \"{course}\" పూర్తి చేయండి (గడువు {date}): {link}",
        "login_code": "సైన్ ఇన్ చేయడానికి మీ కోడ్ {code}. ఇది 5 నిమిషాలు పనిచేస్తుంది. ఎవరికీ చెప్పకండి.",
        "reset_code": ("కొత్త పాస్‌వర్డ్ పెట్టడానికి మీ కోడ్ {code}. ఇది 5 నిమిషాలు పనిచేస్తుంది. ఎవరికీ "
                       "చెప్పకండి. మీరు అడగకపోతే, HRకి చెప్పండి."),
        "test": "నమస్కారం {name}, ఇది HRMS నుండి టెస్ట్ మెసేజ్.",
    },
    "kn": {
        "payslip_ready": "ನಮಸ್ಕಾರ {name}, {month} ತಿಂಗಳ ನಿಮ್ಮ ಪೇಸ್ಲಿಪ್ ಸಿದ್ಧವಾಗಿದೆ. ನಿವ್ವಳ ಸಂಬಳ: {net}.",
        "salary_paid": "ನಮಸ್ಕಾರ {name}, {date} ರಂದು ನಿಮ್ಮ ಬ್ಯಾಂಕ್ ಖಾತೆಗೆ {amount} ಜಮಾ ಆಗಿದೆ.",
        "certificate_ready": "ನಮಸ್ಕಾರ {name}, {year} ರ ನಿಮ್ಮ {form} (TDS ಪ್ರಮಾಣಪತ್ರ) ನನ್ನ ತೆರಿಗೆಯಲ್ಲಿ ಸಿದ್ಧವಾಗಿದೆ.",
        "advance_approved": ("ನಮಸ್ಕಾರ {name}, ನಿಮ್ಮ {amount} ಸಂಬಳದ ಮುಂಗಡಕ್ಕೆ ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿದೆ. ಶೀಘ್ರದಲ್ಲೇ "
                             "ಪಾವತಿಸಲಾಗುತ್ತದೆ."),
        "advance_rejected": "ನಮಸ್ಕಾರ {name}, ನಿಮ್ಮ {amount} ಸಂಬಳದ ಮುಂಗಡಕ್ಕೆ ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿಲ್ಲ: {reason}.",
        "advance_paid": ("ನಮಸ್ಕಾರ {name}, ನಿಮ್ಮ {amount} ಸಂಬಳದ ಮುಂಗಡವನ್ನು {date} ರಂದು ಪಾವತಿಸಲಾಗಿದೆ. ಇದನ್ನು ಈ "
                         "ತಿಂಗಳ ಸಂಬಳದಿಂದ ಮುರಿದುಕೊಳ್ಳಲಾಗುತ್ತದೆ."),
        "leave_approved": "ನಮಸ್ಕಾರ {name}, ನಿಮ್ಮ {kind} ರಜೆಗೆ ({dates}) ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿದೆ.",
        "leave_rejected": "ನಮಸ್ಕಾರ {name}, ನಿಮ್ಮ {kind} ರಜೆಗೆ ({dates}) ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿಲ್ಲ.",
        "overtime_approved": "ನಮಸ್ಕಾರ {name}, {date} ರಂದು ನಿಮ್ಮ {hours} ಗಂ ಓವರ್‌ಟೈಮ್‌ಗೆ ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿದೆ.",
        "overtime_rejected": "ನಮಸ್ಕಾರ {name}, {date} ರಂದು ನಿಮ್ಮ {hours} ಗಂ ಓವರ್‌ಟೈಮ್‌ಗೆ ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿಲ್ಲ.",
        "correction_approved": "ನಮಸ್ಕಾರ {name}, {date} ರ ನಿಮ್ಮ ಹಾಜರಾತಿ ತಿದ್ದುಪಡಿಗೆ ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿದೆ.",
        "correction_rejected": "ನಮಸ್ಕಾರ {name}, {date} ರ ನಿಮ್ಮ ಹಾಜರಾತಿ ತಿದ್ದುಪಡಿಗೆ ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿಲ್ಲ.",
        "shift_changed": "ನಮಸ್ಕಾರ {name}, {from} ರಿಂದ ನಿಮ್ಮ ಶಿಫ್ಟ್ {shift}.",
        "hr_message": "ನಮಸ್ಕಾರ {name}, {message}",
        "offer_sent": "ನಮಸ್ಕಾರ {name}, {company} ನಿಮಗೆ ಆಫರ್ ಲೆಟರ್ ಕಳುಹಿಸಿದೆ. ಇಲ್ಲಿ ತೆರೆಯಿರಿ: {link}",
        "candidate_otp": "ನಿಮ್ಮ ಪತ್ರ ತೆರೆಯಲು ನಿಮ್ಮ ಕೋಡ್ {code}. ಇದು 10 ನಿಮಿಷ ಕೆಲಸ ಮಾಡುತ್ತದೆ. ಯಾರಿಗೂ ಹೇಳಬೇಡಿ.",
        "applicant_otp": "ಉದ್ಯೋಗಕ್ಕೆ ಅರ್ಜಿ ಹಾಕಲು ನಿಮ್ಮ ಕೋಡ್ {code}. ಇದು 10 ನಿಮಿಷ ಕೆಲಸ ಮಾಡುತ್ತದೆ. ಯಾರಿಗೂ ಹೇಳಬೇಡಿ.",
        "preboarding_link": ("ನಮಸ್ಕಾರ {name}, ಸ್ವಾಗತ! ಸೇರುವ ಮೊದಲು, ದಯವಿಟ್ಟು ನಿಮ್ಮ ವಿವರಗಳು, ಬ್ಯಾಂಕ್ ಖಾತೆ, ದಾಖಲೆಗಳು "
                             "ಮತ್ತು ಮುಖದ ಫೋಟೋಗಳನ್ನು ಇಲ್ಲಿ ತುಂಬಿರಿ: {link}"),
        "preboarding_fix": ("ನಮಸ್ಕಾರ {name}, HR ನಿಮ್ಮ ಸೇರುವ ವಿವರಗಳನ್ನು ಪರಿಶೀಲಿಸಿದ್ದಾರೆ. ದಯವಿಟ್ಟು \"{part}\" "
                            "ಸರಿಪಡಿಸಿ: {note}"),
        "appointment_ready": "ನಮಸ್ಕಾರ {name}, ನಿಮ್ಮ ನೇಮಕಾತಿ ಪತ್ರ ಸಹಿಗೆ ಸಿದ್ಧವಾಗಿದೆ: {link}",
        "sign_request": "ನಮಸ್ಕಾರ {name}, {company} ನಿಮಗೆ \"{doc}\" ಸಹಿಗಾಗಿ ಕಳುಹಿಸಿದೆ. ಇಲ್ಲಿ ತೆರೆಯಿರಿ: {link}",
        "sign_code": "ಸಹಿ ಮಾಡಬೇಕಾದ ದಾಖಲೆ ತೆರೆಯಲು ನಿಮ್ಮ ಕೋಡ್ {code}. ಇದು 10 ನಿಮಿಷ ಕೆಲಸ ಮಾಡುತ್ತದೆ. ಯಾರಿಗೂ ಹೇಳಬೇಡಿ.",
        "sign_reminder": "ನಮಸ್ಕಾರ {name}, ಜ್ಞಾಪನೆ: \"{doc}\" ನಿಮ್ಮ ಸಹಿಗಾಗಿ ಕಾಯುತ್ತಿದೆ: {link}",
        "sign_done": "ನಮಸ್ಕಾರ {name}, \"{doc}\" ಗೆ ಎಲ್ಲರೂ ಸಹಿ ಮಾಡಿದ್ದಾರೆ. ನಿಮ್ಮ ಪ್ರತಿ: {link}",
        "gate_pass_approved": "ನಮಸ್ಕಾರ {name}, {times} ಗಾಗಿ ನಿಮ್ಮ ಗೇಟ್ ಪಾಸ್‌ಗೆ ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿದೆ. ಗೇಟ್‌ನಲ್ಲಿ ತೋರಿಸಿ.",
        "gate_pass_rejected": "ನಮಸ್ಕಾರ {name}, {times} ಗಾಗಿ ನಿಮ್ಮ ಗೇಟ್ ಪಾಸ್‌ಗೆ ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿಲ್ಲ.",
        "visitor_at_gate": ("ನಮಸ್ಕಾರ {name}, {visitor} ನಿಮ್ಮನ್ನು ಭೇಟಿ ಮಾಡಲು ಗೇಟ್‌ನಲ್ಲಿದ್ದಾರೆ. ಆ್ಯಪ್‌ನಲ್ಲಿ ಒಳಗೆ "
                            "ಬಿಡಿ ಅಥವಾ ಈಗ ಬೇಡ ಎನ್ನಿ, ಅಥವಾ ಇಲ್ಲಿ ಉತ್ತರಿಸಿ 'ನಿಮಗಾಗಿ ಕಾಯುತ್ತಿವೆ' ಆರಿಸಿ."),
        "visitor_invite": ("ನಮಸ್ಕಾರ {name}, {company} {date} ರಂದು ನಿಮ್ಮನ್ನು ನಿರೀಕ್ಷಿಸುತ್ತಿದೆ. ಗೇಟ್‌ನಲ್ಲಿ ಈ ಕೋಡ್ "
                           "ತೋರಿಸಿ: {code}"),
        "training_due": "ನಮಸ್ಕಾರ {name}, ದಯವಿಟ್ಟು ನಿಮ್ಮ ತರಬೇತಿ \"{course}\" ಮುಗಿಸಿ ({date} ರೊಳಗೆ): {link}",
        "login_code": "ಸೈನ್ ಇನ್ ಮಾಡಲು ನಿಮ್ಮ ಕೋಡ್ {code}. ಇದು 5 ನಿಮಿಷ ಕೆಲಸ ಮಾಡುತ್ತದೆ. ಇದನ್ನು ಯಾರಿಗೂ ಹೇಳಬೇಡಿ.",
        "reset_code": ("ಹೊಸ ಪಾಸ್‌ವರ್ಡ್ ಸೆಟ್ ಮಾಡಲು ನಿಮ್ಮ ಕೋಡ್ {code}. ಇದು 5 ನಿಮಿಷ ಕೆಲಸ ಮಾಡುತ್ತದೆ. ಯಾರಿಗೂ ಹೇಳಬೇಡಿ. "
                       "ನೀವು ಇದನ್ನು ಕೇಳದಿದ್ದರೆ, HR ಗೆ ತಿಳಿಸಿ."),
        "test": "ನಮಸ್ಕಾರ {name}, ಇದು HRMS ನಿಂದ ಪರೀಕ್ಷಾ ಸಂದೇಶ.",
    },
    "bn": {
        "payslip_ready": "হ্যালো {name}, {month}-এর পে-স্লিপ তৈরি। হাতে পাবেন: {net}।",
        "salary_paid": "হ্যালো {name}, {date}-এ আপনার ব্যাংক অ্যাকাউন্টে {amount} জমা হয়েছে।",
        "certificate_ready": "হ্যালো {name}, {year}-এর আপনার {form} (TDS সার্টিফিকেট) আমার ট্যাক্সে তৈরি আছে।",
        "advance_approved": "হ্যালো {name}, আপনার {amount}-এর বেতনের অ্যাডভান্স অনুমোদিত হয়েছে। শীঘ্রই দেওয়া হবে।",
        "advance_rejected": "হ্যালো {name}, আপনার {amount}-এর বেতনের অ্যাডভান্স অনুমোদন হয়নি: {reason}।",
        "advance_paid": ("হ্যালো {name}, আপনার {amount}-এর বেতনের অ্যাডভান্স {date}-এ দেওয়া হয়েছে। এটা এই মাসের "
                         "বেতন থেকে কাটা হবে।"),
        "leave_approved": "হ্যালো {name}, আপনার {kind} ছুটি ({dates}) অনুমোদিত হয়েছে।",
        "leave_rejected": "হ্যালো {name}, আপনার {kind} ছুটি ({dates}) অনুমোদন হয়নি।",
        "overtime_approved": "হ্যালো {name}, {date}-এর আপনার {hours} ঘণ্টা ওভারটাইম অনুমোদিত হয়েছে।",
        "overtime_rejected": "হ্যালো {name}, {date}-এর আপনার {hours} ঘণ্টা ওভারটাইম অনুমোদন হয়নি।",
        "correction_approved": "হ্যালো {name}, {date}-এর আপনার হাজিরা সংশোধন অনুমোদিত হয়েছে।",
        "correction_rejected": "হ্যালো {name}, {date}-এর আপনার হাজিরা সংশোধন অনুমোদন হয়নি।",
        "shift_changed": "হ্যালো {name}, {from} থেকে আপনার শিফট {shift}।",
        "hr_message": "হ্যালো {name}, {message}",
        "offer_sent": "হ্যালো {name}, {company} আপনাকে একটা অফার লেটার পাঠিয়েছে। এখানে খুলুন: {link}",
        "candidate_otp": "আপনার চিঠি খোলার কোড {code}। এটা 10 মিনিট কাজ করবে। কাউকে বলবেন না।",
        "applicant_otp": "চাকরিতে আবেদনের জন্য আপনার কোড {code}। এটা 10 মিনিট কাজ করবে। কাউকে বলবেন না।",
        "preboarding_link": ("হ্যালো {name}, স্বাগতম! জয়েন করার আগে এখানে আপনার তথ্য, ব্যাংক অ্যাকাউন্ট, "
                             "ডকুমেন্ট আর মুখের ছবি দিন: {link}"),
        "preboarding_fix": "হ্যালো {name}, HR আপনার জয়েনিংয়ের তথ্য দেখেছে। \"{part}\" ঠিক করুন: {note}",
        "appointment_ready": "হ্যালো {name}, আপনার নিয়োগপত্র সই করার জন্য তৈরি: {link}",
        "sign_request": "হ্যালো {name}, {company} আপনাকে \"{doc}\" সই করতে পাঠিয়েছে। এখানে খুলুন: {link}",
        "sign_code": "সই করার ডকুমেন্ট খোলার কোড {code}। এটা 10 মিনিট কাজ করবে। কাউকে বলবেন না।",
        "sign_reminder": "হ্যালো {name}, মনে করিয়ে দিচ্ছি: \"{doc}\" আপনার সইয়ের অপেক্ষায়: {link}",
        "sign_done": "হ্যালো {name}, \"{doc}\"-এ সবাই সই করেছেন। আপনার কপি: {link}",
        "gate_pass_approved": "হ্যালো {name}, {times}-এর জন্য আপনার গেট পাস অনুমোদিত হয়েছে। গেটে দেখান।",
        "gate_pass_rejected": "হ্যালো {name}, {times}-এর জন্য আপনার গেট পাস অনুমোদন হয়নি।",
        "visitor_at_gate": ("হ্যালো {name}, {visitor} আপনার সাথে দেখা করতে গেটে এসেছেন। অ্যাপে অনুমতি দিন বা এখন "
                            "নয় বলুন, অথবা এখানে উত্তর দিয়ে 'আপনার অপেক্ষায়' বেছে নিন।"),
        "visitor_invite": "হ্যালো {name}, {date}-এ {company} আপনার আসার অপেক্ষায়। গেটে এই কোডটা দেখান: {code}",
        "training_due": "হ্যালো {name}, আপনার ট্রেনিং \"{course}\" শেষ করুন (শেষ তারিখ {date}): {link}",
        "login_code": "সাইন ইন করার কোড {code}। এটা 5 মিনিট কাজ করবে। কাউকে বলবেন না।",
        "reset_code": ("নতুন পাসওয়ার্ড সেট করার কোড {code}। এটা 5 মিনিট কাজ করবে। কাউকে বলবেন না। আপনি না চেয়ে "
                       "থাকলে HR-কে জানান।"),
        "test": "হ্যালো {name}, এটা HRMS-এর একটা টেস্ট মেসেজ।",
    },
    "ml": {
        "payslip_ready": ("നമസ്കാരം {name}, {month} മാസത്തെ നിങ്ങളുടെ പേസ്ലിപ്പ് തയ്യാറാണ്. കൈയിൽ കിട്ടുന്ന "
                          "ശമ്പളം: {net}."),
        "salary_paid": "നമസ്കാരം {name}, {date}-ന് നിങ്ങളുടെ ബാങ്ക് അക്കൗണ്ടിലേക്ക് {amount} ക്രെഡിറ്റ് ചെയ്തു.",
        "certificate_ready": "നമസ്കാരം {name}, {year}-ലെ നിങ്ങളുടെ {form} (TDS സർട്ടിഫിക്കറ്റ്) My Tax-ൽ തയ്യാറാണ്.",
        "advance_approved": "നമസ്കാരം {name}, നിങ്ങളുടെ {amount} ശമ്പള അഡ്വാൻസ് അംഗീകരിച്ചു. ഉടൻ നൽകും.",
        "advance_rejected": "നമസ്കാരം {name}, നിങ്ങളുടെ {amount} ശമ്പള അഡ്വാൻസ് അംഗീകരിച്ചില്ല: {reason}.",
        "advance_paid": ("നമസ്കാരം {name}, നിങ്ങളുടെ {amount} ശമ്പള അഡ്വാൻസ് {date}-ന് നൽകി. ഇത് ഈ മാസത്തെ "
                         "ശമ്പളത്തിൽ നിന്ന് പിടിക്കും."),
        "leave_approved": "നമസ്കാരം {name}, നിങ്ങളുടെ {kind} ലീവ് ({dates}) അംഗീകരിച്ചു.",
        "leave_rejected": "നമസ്കാരം {name}, നിങ്ങളുടെ {kind} ലീവ് ({dates}) അംഗീകരിച്ചില്ല.",
        "overtime_approved": "നമസ്കാരം {name}, {date}-ലെ നിങ്ങളുടെ {hours} മണിക്കൂർ ഓവർടൈം അംഗീകരിച്ചു.",
        "overtime_rejected": "നമസ്കാരം {name}, {date}-ലെ നിങ്ങളുടെ {hours} മണിക്കൂർ ഓവർടൈം അംഗീകരിച്ചില്ല.",
        "correction_approved": "നമസ്കാരം {name}, {date}-ലെ ഹാജർ തിരുത്താനുള്ള നിങ്ങളുടെ അപേക്ഷ അംഗീകരിച്ചു.",
        "correction_rejected": "നമസ്കാരം {name}, {date}-ലെ ഹാജർ തിരുത്താനുള്ള നിങ്ങളുടെ അപേക്ഷ അംഗീകരിച്ചില്ല.",
        "shift_changed": "നമസ്കാരം {name}, {from} മുതൽ നിങ്ങളുടെ ഷിഫ്റ്റ് {shift} ആണ്.",
        "hr_message": "നമസ്കാരം {name}, {message}",
        "offer_sent": "നമസ്കാരം {name}, {company} നിങ്ങൾക്ക് ഒരു ഓഫർ ലെറ്റർ അയച്ചിട്ടുണ്ട്. ഇവിടെ തുറക്കൂ: {link}",
        "candidate_otp": ("നിങ്ങളുടെ കത്ത് തുറക്കാനുള്ള കോഡ് {code} ആണ്. ഇത് 10 മിനിറ്റ് മാത്രം പ്രവർത്തിക്കും. "
                          "ആരോടും പറയരുത്."),
        "applicant_otp": ("ജോലിക്ക് അപേക്ഷിക്കാനുള്ള നിങ്ങളുടെ കോഡ് {code} ആണ്. ഇത് 10 മിനിറ്റ് മാത്രം "
                          "പ്രവർത്തിക്കും. ആരോടും പറയരുത്."),
        "preboarding_link": ("നമസ്കാരം {name}, സ്വാഗതം! ജോയിൻ ചെയ്യുന്നതിന് മുമ്പ് നിങ്ങളുടെ വിവരങ്ങൾ, ബാങ്ക് "
                             "അക്കൗണ്ട്, ഡോക്യുമെന്റുകൾ, മുഖത്തിന്റെ ഫോട്ടോകൾ എന്നിവ ഇവിടെ നൽകൂ: {link}"),
        "preboarding_fix": ("നമസ്കാരം {name}, HR നിങ്ങളുടെ ജോയിനിംഗ് വിവരങ്ങൾ പരിശോധിച്ചു. ദയവായി \"{part}\" "
                            "തിരുത്തൂ: {note}"),
        "appointment_ready": "നമസ്കാരം {name}, നിങ്ങളുടെ നിയമന കത്ത് ഒപ്പിടാൻ തയ്യാറാണ്: {link}",
        "sign_request": ("നമസ്കാരം {name}, {company} നിങ്ങൾക്ക് \"{doc}\" ഒപ്പിടാൻ അയച്ചിട്ടുണ്ട്. ഇവിടെ തുറക്കൂ: "
                         "{link}"),
        "sign_code": ("ഒപ്പിടാനുള്ള ഡോക്യുമെന്റ് തുറക്കാനുള്ള കോഡ് {code} ആണ്. ഇത് 10 മിനിറ്റ് മാത്രം "
                      "പ്രവർത്തിക്കും. ആരോടും പറയരുത്."),
        "sign_reminder": "നമസ്കാരം {name}, ഓർമ്മപ്പെടുത്തൽ: \"{doc}\" നിങ്ങളുടെ ഒപ്പിനായി കാത്തിരിക്കുന്നു: {link}",
        "sign_done": "നമസ്കാരം {name}, \"{doc}\" എല്ലാവരും ഒപ്പിട്ടു. നിങ്ങളുടെ കോപ്പി: {link}",
        "gate_pass_approved": ("നമസ്കാരം {name}, {times} സമയത്തേക്കുള്ള നിങ്ങളുടെ ഗേറ്റ് പാസ് അംഗീകരിച്ചു. "
                               "ഗേറ്റിൽ ഇത് കാണിക്കൂ."),
        "gate_pass_rejected": "നമസ്കാരം {name}, {times} സമയത്തേക്കുള്ള നിങ്ങളുടെ ഗേറ്റ് പാസ് അംഗീകരിച്ചില്ല.",
        "visitor_at_gate": ("നമസ്കാരം {name}, നിങ്ങളെ കാണാൻ {visitor} ഗേറ്റിൽ ഉണ്ട്. ആപ്പിൽ അനുവദിക്കുക "
                            "അല്ലെങ്കിൽ ഇപ്പോൾ പറ്റില്ല എന്ന് പറയുക, അല്ലെങ്കിൽ ഇവിടെ മറുപടി നൽകി 'നിങ്ങൾ "
                            "നോക്കേണ്ടവ' തിരഞ്ഞെടുക്കുക."),
        "visitor_invite": ("നമസ്കാരം {name}, {date}-ന് {company} നിങ്ങളെ പ്രതീക്ഷിക്കുന്നു. ഗേറ്റിൽ ഈ കോഡ് "
                           "കാണിക്കൂ: {code}"),
        "training_due": ("നമസ്കാരം {name}, ദയവായി നിങ്ങളുടെ പരിശീലനം \"{course}\" പൂർത്തിയാക്കൂ (അവസാന തീയതി "
                         "{date}): {link}"),
        "login_code": ("സൈൻ ഇൻ ചെയ്യാനുള്ള നിങ്ങളുടെ കോഡ് {code} ആണ്. ഇത് 5 മിനിറ്റ് മാത്രം പ്രവർത്തിക്കും. "
                       "ആരോടും പറയരുത്."),
        "reset_code": ("പുതിയ പാസ്‌വേഡ് സെറ്റ് ചെയ്യാനുള്ള നിങ്ങളുടെ കോഡ് {code} ആണ്. ഇത് 5 മിനിറ്റ് മാത്രം "
                       "പ്രവർത്തിക്കും. ആരോടും പറയരുത്. നിങ്ങൾ ഇത് ചോദിച്ചില്ലെങ്കിൽ HR-നെ അറിയിക്കൂ."),
        "test": "നമസ്കാരം {name}, ഇത് HRMS-ൽ നിന്നുള്ള ഒരു ടെസ്റ്റ് മെസേജ് ആണ്.",
    },
    "ur": {
        "payslip_ready": "السلام علیکم {name}، آپ کی {month} کی پے سلپ تیار ہے۔ خالص تنخواہ: {net}۔",
        "salary_paid": "السلام علیکم {name}، {date} کو آپ کے بینک اکاؤنٹ میں {amount} جمع ہو گئے ہیں۔",
        "certificate_ready": "السلام علیکم {name}، {year} کا آپ کا {form} (TDS سرٹیفکیٹ) \"میرا ٹیکس\" میں تیار ہے۔",
        "advance_approved": "السلام علیکم {name}، آپ کا {amount} کا تنخواہ ایڈوانس منظور ہو گیا۔ یہ جلد دیا جائے گا۔",
        "advance_rejected": "السلام علیکم {name}، آپ کا {amount} کا تنخواہ ایڈوانس منظور نہیں ہوا: {reason}۔",
        "advance_paid": ("السلام علیکم {name}، آپ کا {amount} کا تنخواہ ایڈوانس {date} کو دے دیا گیا۔ یہ اس مہینے "
                         "کی تنخواہ سے کاٹا جائے گا۔"),
        "leave_approved": "السلام علیکم {name}، آپ کی {kind} چھٹی ({dates}) منظور ہو گئی۔",
        "leave_rejected": "السلام علیکم {name}، آپ کی {kind} چھٹی ({dates}) منظور نہیں ہوئی۔",
        "overtime_approved": "السلام علیکم {name}، {date} کا آپ کا {hours} گھنٹے کا اوور ٹائم منظور ہو گیا۔",
        "overtime_rejected": "السلام علیکم {name}، {date} کا آپ کا {hours} گھنٹے کا اوور ٹائم منظور نہیں ہوا۔",
        "correction_approved": "السلام علیکم {name}، {date} کی آپ کی حاضری کی درستگی منظور ہو گئی۔",
        "correction_rejected": "السلام علیکم {name}، {date} کی آپ کی حاضری کی درستگی منظور نہیں ہوئی۔",
        "shift_changed": "السلام علیکم {name}، {from} سے آپ کی شفٹ {shift} ہے۔",
        "hr_message": "السلام علیکم {name}، {message}",
        "offer_sent": "السلام علیکم {name}، {company} نے آپ کو آفر لیٹر بھیجا ہے۔ یہاں کھولیں: {link}",
        "candidate_otp": "آپ کا خط کھولنے کا کوڈ {code} ہے۔ یہ 10 منٹ تک چلتا ہے۔ کسی کو نہ بتائیں۔",
        "applicant_otp": "نوکری کی درخواست کے لیے آپ کا کوڈ {code} ہے۔ یہ 10 منٹ تک چلتا ہے۔ کسی کو نہ بتائیں۔",
        "preboarding_link": ("السلام علیکم {name}، خوش آمدید! جوائن کرنے سے پہلے براہ کرم یہاں اپنی تفصیلات، بینک "
                             "اکاؤنٹ، دستاویزات اور چہرے کی فوٹو بھریں: {link}"),
        "preboarding_fix": ("السلام علیکم {name}، HR نے آپ کی جوائننگ کی تفصیلات چیک کیں۔ براہ کرم \"{part}\" "
                            "ٹھیک کریں: {note}"),
        "appointment_ready": "السلام علیکم {name}، آپ کا تقرری کا خط دستخط کے لیے تیار ہے: {link}",
        "sign_request": "السلام علیکم {name}، {company} نے آپ کو \"{doc}\" دستخط کے لیے بھیجا ہے۔ یہاں کھولیں: {link}",
        "sign_code": "دستخط والی دستاویز کھولنے کا آپ کا کوڈ {code} ہے۔ یہ 10 منٹ تک چلتا ہے۔ کسی کو نہ بتائیں۔",
        "sign_reminder": "السلام علیکم {name}، یاد دہانی: \"{doc}\" آپ کے دستخط کا انتظار کر رہا ہے: {link}",
        "sign_done": "السلام علیکم {name}، \"{doc}\" پر سب نے دستخط کر دیے۔ آپ کی کاپی: {link}",
        "gate_pass_approved": "السلام علیکم {name}، {times} کے لیے آپ کا گیٹ پاس منظور ہو گیا۔ گیٹ پر دکھائیں۔",
        "gate_pass_rejected": "السلام علیکم {name}، {times} کے لیے آپ کا گیٹ پاس منظور نہیں ہوا۔",
        "visitor_at_gate": ("السلام علیکم {name}، {visitor} آپ سے ملنے گیٹ پر ہیں۔ ایپ میں اجازت دیں یا \"ابھی "
                            "نہیں\" کہیں، یا یہاں جواب دے کر 'آپ کا انتظار' چنیں۔"),
        "visitor_invite": ("السلام علیکم {name}، {company} {date} کو آپ کا انتظار کرے گی۔ گیٹ پر یہ کوڈ دکھائیں: "
                           "{code}"),
        "training_due": "السلام علیکم {name}، براہ کرم اپنی ٹریننگ \"{course}\" مکمل کریں (آخری تاریخ {date}): {link}",
        "login_code": "سائن ان کے لیے آپ کا کوڈ {code} ہے۔ یہ 5 منٹ تک چلتا ہے۔ کسی کو نہ بتائیں۔",
        "reset_code": ("نیا پاس ورڈ بنانے کے لیے آپ کا کوڈ {code} ہے۔ یہ 5 منٹ تک چلتا ہے۔ کسی کو نہ بتائیں۔ اگر "
                       "آپ نے یہ نہیں مانگا تو HR کو بتائیں۔"),
        "test": "السلام علیکم {name}، یہ HRMS کی طرف سے ٹیسٹ پیغام ہے۔",
    },
}
LEAVE_KINDS = {
    "en": {"casual": "casual", "sick": "sick", "earned": "paid", "comp_off": "comp-off", "short": "short"},
    "hi": {"casual": "कैज़ुअल", "sick": "बीमारी की", "earned": "अर्जित", "comp_off": "कॉम्प-ऑफ़", "short": "छोटी"},
    "ar": {"casual": "عارضة", "sick": "مرضية", "earned": "سنوية", "comp_off": "تعويضية", "short": "قصيرة"},
    "mr": {
        "casual": "किरकोळ",
        "sick": "आजारपणाची",
        "earned": "पगारी",
        "comp_off": "कॉम्प-ऑफ",
        "short": "शॉर्ट",
    },
    "ta": {
        "casual": "சாதாரண",
        "sick": "மருத்துவ",
        "earned": "சம்பளத்துடன்",
        "comp_off": "மாற்று",
        "short": "குறுகிய",
    },
    "te": {
        "casual": "క్యాజువల్",
        "sick": "అనారోగ్య",
        "earned": "జీతంతో కూడిన",
        "comp_off": "కాంప్-ఆఫ్",
        "short": "షార్ట్",
    },
    "kn": {
        "casual": "ಸಾಂದರ್ಭಿಕ",
        "sick": "ಅನಾರೋಗ್ಯ",
        "earned": "ವೇತನ ಸಹಿತ",
        "comp_off": "ಕಾಂಪ್-ಆಫ್",
        "short": "ಶಾರ್ಟ್",
    },
    "bn": {
        "casual": "ক্যাজুয়াল",
        "sick": "অসুস্থতার",
        "earned": "বেতনসহ",
        "comp_off": "কম্প-অফ",
        "short": "শর্ট",
    },
    "ml": {
        "casual": "കാഷ്വൽ",
        "sick": "അസുഖ",
        "earned": "ശമ്പളമുള്ള",
        "comp_off": "കോമ്പ്-ഓഫ്",
        "short": "ഷോർട്ട്",
    },
    "ur": {
        "casual": "عام",
        "sick": "بیماری کی",
        "earned": "تنخواہ والی",
        "comp_off": "کمپ آف",
        "short": "شارٹ",
    },
}

# Calling codes for numbers saved without one, by the employee's entity country
CALLING = {"IN": "91", "AE": "971", "SA": "966", "QA": "974", "KW": "965", "OM": "968", "BH": "973"}

DEFAULTS = {"provider": "test", "channel": "whatsapp", "events": {e: True for e in EVENTS},
            "templates": {e: f"hrms_{e}" for e in EVENTS},
            "meta": {"phone_number_id": "", "api_version": "v26.0"},
            # Phase 9: Twilio WhatsApp needs an approved Content template (HX...) per event and
            # language ("payslip_ready:hi"); without one the text goes as Body (inside 24 h only)
            "twilio": {"account_sid": "", "from_sms": "", "from_whatsapp": "", "content_sids": {}},
            # roadmap 23: SMS through an Android phone (SMS Gateway for Android)
            "sms_via": "provider",
            "android": {"url": "", "username": "", "limit_minute": 20, "limit_day": 300},
            # roadmap 24: an Indian SMS aggregator with DLT (msg91 / generic)
            "india": {"mode": "msg91", "pe_id": "", "header": "", "templates": {}, "report_secret": "",
                      "generic": {"method": "POST", "url": "", "body": "", "content_type": "json",
                                  "success_text": ""}}}


# ─────────────────────────────────────────────────────────────── settings

def settings_of(db: Session) -> dict:
    row = db.get(AppSetting, KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    out = json.loads(json.dumps(DEFAULTS))
    for k, v in saved.items():
        if v is None or (isinstance(out.get(k), dict) and not isinstance(v, dict)):
            continue                                    # a broken stored section: the defaults stand
        out[k] = {**out[k], **v} if isinstance(out.get(k), dict) else v
    return out


def _secret(db: Session, key: str) -> str | None:
    row = db.get(AppSetting, key)
    return secretbox.open_(row.value) if row and row.value else None


def save_settings(db: Session, changes: dict, meta_token: str | None = None, twilio_token: str | None = None,
                  android_password: str | None = None, india_key: str | None = None) -> dict:
    cur = settings_of(db)
    if not (cur.get("india") or {}).get("report_secret"):       # roadmap 24: the delivery-report address
        import secrets as _secrets
        cur.setdefault("india", {})["report_secret"] = _secrets.token_urlsafe(24)
    for k, v in changes.items():
        if v is None or (isinstance(cur.get(k), dict) and not isinstance(v, dict)):
            continue                                    # null or a non-object section: nothing to change
        cur[k] = {**cur[k], **v} if isinstance(cur.get(k), dict) else v
    for key, value in ((KEY, json.dumps(cur)), (META_TOKEN, secretbox.seal(meta_token) if meta_token else None),
                       (TWILIO_TOKEN, secretbox.seal(twilio_token) if twilio_token else None),
                       (ANDROID_PASSWORD, secretbox.seal(android_password) if android_password else None),
                       (INDIA_KEY, secretbox.seal(india_key) if india_key else None)):
        if value is None and key != KEY:
            continue
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=value))
        else:
            row.value = value
    db.commit()
    return cur


def has_secret(db: Session, key: str) -> bool:
    row = db.get(AppSetting, key)
    return bool(row and row.value)


# ─────────────────────────────────────────────────────────────── numbers and text

def e164(phone: str | None, country: str | None) -> str | None:
    """+<country><number>: as saved if it starts with + (or 00), else with the entity's calling code."""
    if not phone:
        return None
    p = re.sub(r"[^\d+]", "", phone)
    if p.startswith("00"):
        p = "+" + p[2:]
    if p.startswith("+"):
        return p if 8 <= len(p) <= 16 else None
    p = p.lstrip("0")
    code = CALLING.get((country or "IN").upper(), "91")
    if p.startswith(code) and len(p) > 10:
        return "+" + p
    return f"+{code}{p}" if 7 <= len(p) <= 12 else None


# The in-app notification's title for a worker in Hindi / Arabic (its text is the message's)
TITLES = {
    "hi": {"payslip_ready": "पे-स्लिप तैयार है", "salary_paid": "वेतन जमा हुआ", "certificate_ready": "टीडीएस प्रमाणपत्र तैयार है",
           "advance_approved": "सैलरी एडवांस मंज़ूर", "advance_rejected": "सैलरी एडवांस मंज़ूर नहीं हुआ",
           "advance_paid": "सैलरी एडवांस दे दिया गया", "leave_approved": "छुट्टी मंज़ूर",
           "leave_rejected": "छुट्टी मंज़ूर नहीं हुई", "overtime_approved": "ओवरटाइम मंज़ूर",
           "overtime_rejected": "ओवरटाइम मंज़ूर नहीं हुआ", "correction_approved": "हाज़िरी सुधार मंज़ूर",
           "correction_rejected": "हाज़िरी सुधार मंज़ूर नहीं हुआ", "shift_changed": "शिफ़्ट बदली गई",
           "gate_pass_approved": "गेट पास मंज़ूर", "gate_pass_rejected": "गेट पास मंज़ूर नहीं हुआ",
           "visitor_at_gate": "गेट पर आपसे मिलने कोई आया है", "training_due": "ट्रेनिंग पूरी करनी है"},
    "ar": {"payslip_ready": "قسيمة الراتب جاهزة", "salary_paid": "تم إيداع الراتب", "certificate_ready": "شهادة الضريبة جاهزة",
           "advance_approved": "تمت الموافقة على سلفة الراتب", "advance_rejected": "لم تتم الموافقة على سلفة الراتب",
           "advance_paid": "تم صرف سلفة الراتب", "leave_approved": "تمت الموافقة على الإجازة",
           "leave_rejected": "لم تتم الموافقة على الإجازة", "overtime_approved": "تمت الموافقة على العمل الإضافي",
           "overtime_rejected": "لم تتم الموافقة على العمل الإضافي", "correction_approved": "تمت الموافقة على تصحيح الحضور",
           "correction_rejected": "لم تتم الموافقة على تصحيح الحضور", "shift_changed": "تم تغيير الوردية",
           "gate_pass_approved": "تمت الموافقة على تصريح الخروج", "gate_pass_rejected": "لم تتم الموافقة على تصريح الخروج",
           "visitor_at_gate": "زائر عند البوابة لمقابلتك", "training_due": "تدريب مطلوب إكماله"},
    "mr": {
        "payslip_ready": "पेस्लिप तयार आहे",
        "salary_paid": "पगार जमा झाला",
        "certificate_ready": "तुमचे TDS प्रमाणपत्र तयार आहे",
        "advance_approved": "पगार ॲडव्हान्स मंजूर",
        "advance_rejected": "पगार ॲडव्हान्स मंजूर झाला नाही",
        "advance_paid": "पगार ॲडव्हान्स दिला",
        "leave_approved": "रजा मंजूर",
        "leave_rejected": "रजा मंजूर झाली नाही",
        "overtime_approved": "ओव्हरटाइम मंजूर",
        "overtime_rejected": "ओव्हरटाइम मंजूर झाला नाही",
        "correction_approved": "हजेरी दुरुस्ती मंजूर",
        "correction_rejected": "हजेरी दुरुस्ती मंजूर झाली नाही",
        "shift_changed": "शिफ्ट बदलली",
        "gate_pass_approved": "गेट पास मंजूर",
        "gate_pass_rejected": "गेट पास मंजूर झाला नाही",
        "visitor_at_gate": "तुम्हाला भेटायला गेटवर कोणीतरी आले आहे",
        "training_due": "ट्रेनिंग पूर्ण करायची आहे",
    },
    "ta": {
        "payslip_ready": "பேஸ்லிப் தயார்",
        "salary_paid": "சம்பளம் வரவு வைக்கப்பட்டது",
        "certificate_ready": "உங்கள் TDS சான்றிதழ் தயார்",
        "advance_approved": "சம்பள முன்பணம் அனுமதிக்கப்பட்டது",
        "advance_rejected": "சம்பள முன்பணம் அனுமதிக்கப்படவில்லை",
        "advance_paid": "சம்பள முன்பணம் வழங்கப்பட்டது",
        "leave_approved": "விடுப்பு அனுமதிக்கப்பட்டது",
        "leave_rejected": "விடுப்பு நிராகரிக்கப்பட்டது",
        "overtime_approved": "ஓவர்டைம் அனுமதிக்கப்பட்டது",
        "overtime_rejected": "ஓவர்டைம் நிராகரிக்கப்பட்டது",
        "correction_approved": "வருகைத் திருத்தம் அனுமதிக்கப்பட்டது",
        "correction_rejected": "வருகைத் திருத்தம் அனுமதிக்கப்படவில்லை",
        "shift_changed": "ஷிஃப்ட் மாற்றப்பட்டது",
        "gate_pass_approved": "கேட் பாஸ் அனுமதிக்கப்பட்டது",
        "gate_pass_rejected": "கேட் பாஸ் அனுமதிக்கப்படவில்லை",
        "visitor_at_gate": "உங்களைப் பார்க்க கேட்டில் ஒருவர் வந்துள்ளார்",
        "training_due": "முடிக்க வேண்டிய பயிற்சி",
    },
    "te": {
        "payslip_ready": "పేస్లిప్ సిద్ధం",
        "salary_paid": "జీతం జమ అయింది",
        "certificate_ready": "మీ TDS సర్టిఫికెట్ సిద్ధంగా ఉంది",
        "advance_approved": "జీతం అడ్వాన్స్ ఆమోదించారు",
        "advance_rejected": "జీతం అడ్వాన్స్ ఆమోదించలేదు",
        "advance_paid": "జీతం అడ్వాన్స్ చెల్లించారు",
        "leave_approved": "సెలవు ఆమోదించారు",
        "leave_rejected": "సెలవు తిరస్కరించారు",
        "overtime_approved": "ఓవర్‌టైమ్ ఆమోదించారు",
        "overtime_rejected": "ఓవర్‌టైమ్ తిరస్కరించారు",
        "correction_approved": "హాజరు సవరణ ఆమోదించారు",
        "correction_rejected": "హాజరు సవరణ ఆమోదించలేదు",
        "shift_changed": "షిఫ్ట్ మారింది",
        "gate_pass_approved": "గేట్ పాస్ ఆమోదించారు",
        "gate_pass_rejected": "గేట్ పాస్ ఆమోదించలేదు",
        "visitor_at_gate": "మిమ్మల్ని కలవడానికి గేట్ దగ్గర సందర్శకులు",
        "training_due": "పూర్తి చేయాల్సిన శిక్షణ",
    },
    "kn": {
        "payslip_ready": "ಪೇಸ್ಲಿಪ್ ಸಿದ್ಧವಾಗಿದೆ",
        "salary_paid": "ಸಂಬಳ ಜಮಾ ಆಗಿದೆ",
        "certificate_ready": "ನಿಮ್ಮ TDS ಪ್ರಮಾಣಪತ್ರ ಸಿದ್ಧವಾಗಿದೆ",
        "advance_approved": "ಸಂಬಳದ ಮುಂಗಡಕ್ಕೆ ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿದೆ",
        "advance_rejected": "ಸಂಬಳದ ಮುಂಗಡಕ್ಕೆ ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿಲ್ಲ",
        "advance_paid": "ಸಂಬಳದ ಮುಂಗಡ ಪಾವತಿಸಲಾಗಿದೆ",
        "leave_approved": "ರಜೆಗೆ ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿದೆ",
        "leave_rejected": "ರಜೆ ತಿರಸ್ಕರಿಸಲಾಗಿದೆ",
        "overtime_approved": "ಓವರ್‌ಟೈಮ್‌ಗೆ ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿದೆ",
        "overtime_rejected": "ಓವರ್‌ಟೈಮ್ ತಿರಸ್ಕರಿಸಲಾಗಿದೆ",
        "correction_approved": "ಹಾಜರಾತಿ ತಿದ್ದುಪಡಿಗೆ ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿದೆ",
        "correction_rejected": "ಹಾಜರಾತಿ ತಿದ್ದುಪಡಿಗೆ ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿಲ್ಲ",
        "shift_changed": "ಶಿಫ್ಟ್ ಬದಲಾಗಿದೆ",
        "gate_pass_approved": "ಗೇಟ್ ಪಾಸ್‌ಗೆ ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿದೆ",
        "gate_pass_rejected": "ಗೇಟ್ ಪಾಸ್‌ಗೆ ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿಲ್ಲ",
        "visitor_at_gate": "ನಿಮ್ಮನ್ನು ಭೇಟಿ ಮಾಡಲು ಗೇಟ್‌ನಲ್ಲಿ ಸಂದರ್ಶಕರು",
        "training_due": "ಮುಗಿಸಬೇಕಾದ ತರಬೇತಿ",
    },
    "bn": {
        "payslip_ready": "পে-স্লিপ তৈরি",
        "salary_paid": "বেতন জমা হয়েছে",
        "certificate_ready": "আপনার TDS সার্টিফিকেট তৈরি",
        "advance_approved": "বেতনের অ্যাডভান্স অনুমোদিত",
        "advance_rejected": "বেতনের অ্যাডভান্স অনুমোদন হয়নি",
        "advance_paid": "বেতনের অ্যাডভান্স দেওয়া হয়েছে",
        "leave_approved": "ছুটি অনুমোদিত",
        "leave_rejected": "ছুটি নামঞ্জুর",
        "overtime_approved": "ওভারটাইম অনুমোদিত",
        "overtime_rejected": "ওভারটাইম নামঞ্জুর",
        "correction_approved": "হাজিরা সংশোধন অনুমোদিত",
        "correction_rejected": "হাজিরা সংশোধন অনুমোদন হয়নি",
        "shift_changed": "শিফট বদলেছে",
        "gate_pass_approved": "গেট পাস অনুমোদিত",
        "gate_pass_rejected": "গেট পাস অনুমোদন হয়নি",
        "visitor_at_gate": "আপনার সাথে দেখা করতে গেটে একজন ভিজিটর",
        "training_due": "ট্রেনিং শেষ করতে হবে",
    },
    "ml": {
        "payslip_ready": "പേസ്ലിപ്പ് തയ്യാർ",
        "salary_paid": "ശമ്പളം ക്രെഡിറ്റ് ചെയ്തു",
        "certificate_ready": "നിങ്ങളുടെ TDS സർട്ടിഫിക്കറ്റ് തയ്യാർ",
        "advance_approved": "ശമ്പള അഡ്വാൻസ് അംഗീകരിച്ചു",
        "advance_rejected": "ശമ്പള അഡ്വാൻസ് അംഗീകരിച്ചില്ല",
        "advance_paid": "ശമ്പള അഡ്വാൻസ് നൽകി",
        "leave_approved": "ലീവ് അംഗീകരിച്ചു",
        "leave_rejected": "ലീവ് നിരസിച്ചു",
        "overtime_approved": "ഓവർടൈം അംഗീകരിച്ചു",
        "overtime_rejected": "ഓവർടൈം നിരസിച്ചു",
        "correction_approved": "ഹാജർ തിരുത്തൽ അംഗീകരിച്ചു",
        "correction_rejected": "ഹാജർ തിരുത്തൽ അംഗീകരിച്ചില്ല",
        "shift_changed": "ഷിഫ്റ്റ് മാറ്റി",
        "gate_pass_approved": "ഗേറ്റ് പാസ് അംഗീകരിച്ചു",
        "gate_pass_rejected": "ഗേറ്റ് പാസ് അംഗീകരിച്ചില്ല",
        "visitor_at_gate": "നിങ്ങളെ കാണാൻ ഒരാൾ ഗേറ്റിൽ",
        "training_due": "പൂർത്തിയാക്കാനുള്ള പരിശീലനം",
    },
    "ur": {
        "payslip_ready": "پے سلپ تیار ہے",
        "salary_paid": "تنخواہ جمع ہو گئی",
        "certificate_ready": "آپ کا TDS سرٹیفکیٹ تیار ہے",
        "advance_approved": "تنخواہ ایڈوانس منظور",
        "advance_rejected": "تنخواہ ایڈوانس منظور نہیں ہوا",
        "advance_paid": "تنخواہ ایڈوانس دے دیا گیا",
        "leave_approved": "چھٹی منظور",
        "leave_rejected": "چھٹی نامنظور",
        "overtime_approved": "اوور ٹائم منظور",
        "overtime_rejected": "اوور ٹائم نامنظور",
        "correction_approved": "حاضری کی درستگی منظور",
        "correction_rejected": "حاضری کی درستگی منظور نہیں ہوئی",
        "shift_changed": "شفٹ بدل گئی",
        "gate_pass_approved": "گیٹ پاس منظور",
        "gate_pass_rejected": "گیٹ پاس منظور نہیں ہوا",
        "visitor_at_gate": "کوئی آپ سے ملنے گیٹ پر ہے",
        "training_due": "مکمل کرنے والی ٹریننگ",
    },
}


# 29 A: in-app only (no WhatsApp template): (title, text)
IN_APP = {
    "hi": {"compoff_approved": ("कॉम्प-ऑफ़ मंज़ूर", "{date} के काम के लिए आपका कॉम्प-ऑफ़ ({days} दिन) मंज़ूर हो गया।"),
           "compoff_rejected": ("कॉम्प-ऑफ़ मंज़ूर नहीं हुआ", "{date} के काम के लिए आपका कॉम्प-ऑफ़ ({days} दिन) मंज़ूर नहीं हुआ।"),
           "doc_verified": ("दस्तावेज़ जाँच लिया गया", "{doc}: HR ने जाँच कर सही पाया।"),
           "doc_rejected": ("दस्तावेज़ स्वीकार नहीं हुआ", "{doc}: HR इसे स्वीकार नहीं कर सका। कृपया ऐप में फिर से जोड़ें।"),
           "help_reply": ("आपके टिकट {number} पर जवाब", "HR ने आपके टिकट पर जवाब दिया है। पढ़ने के लिए खोलें।"),
           "help_solved": ("टिकट {number} हल हो गया", "बताइए कैसा रहा (1–5), या हल न हुआ हो तो फिर से खोलें।"),
           "help_waiting": ("टिकट {number} पर आपका जवाब चाहिए", "HR को आपसे कुछ जानकारी चाहिए। टिकट खोलें।"),
           "sign_request": ("साइन करने के लिए दस्तावेज़", "{doc} ({number})"),
           "sign_reminder": ("याद दिलाना: साइन करने के लिए दस्तावेज़", "{doc} ({number})"),
           "discipline_letter": ('HR का पत्र', "केस {number}: पढ़ने के लिए 'मेरे केस' खोलें।"),
           "discipline_hearing": ('सुनवाई: {when}', "केस {number}। जानकारी के लिए 'मेरे केस' खोलें।"),
           "discipline_appeal_ends": ('अपील का आख़िरी दिन', "केस {number}: अपील करने के लिए 'मेरे केस' खोलें।"),
           "sign_done": ("सबने साइन कर दिया", "{doc} ({number})")},
    "ar": {"compoff_approved": ("تمت الموافقة على يوم التعويض", "تمت الموافقة على يوم التعويض ({days} يوم) عن عمل {date}."),
           "compoff_rejected": ("لم تتم الموافقة على يوم التعويض", "لم تتم الموافقة على يوم التعويض ({days} يوم) عن عمل {date}."),
           "doc_verified": ("تم التحقق من المستند", "{doc}: تحققت منه الموارد البشرية."),
           "doc_rejected": ("لم يُقبل المستند", "{doc}: لم تتمكن الموارد البشرية من قبوله. يرجى إضافته مرة أخرى في التطبيق."),
           "help_reply": ("رد على تذكرتك {number}", "ردّت الموارد البشرية على تذكرتك. افتحها للقراءة."),
           "help_solved": ("تم حل التذكرة {number}", "قيّم الخدمة (1–5)، أو أعد فتحها إن لم تُحل."),
           "help_waiting": ("نحتاج ردك على التذكرة {number}", "تحتاج الموارد البشرية إلى معلومات منك. افتح التذكرة."),
           "sign_request": ("مستند للتوقيع", "{doc} ({number})"),
           "sign_reminder": ("تذكير: مستند للتوقيع", "{doc} ({number})"),
           "discipline_letter": ('خطاب من الموارد البشرية', 'القضية {number}: افتح «قضاياي» لقراءته.'),
           "discipline_hearing": ('جلسة استماع: {when}', 'القضية {number}. افتح «قضاياي» للتفاصيل.'),
           "discipline_appeal_ends": ('آخر يوم للتظلم', 'القضية {number}: افتح «قضاياي» لتقديم التظلم.'),
           "sign_done": ("وقّع الجميع", "{doc} ({number})")},
    "mr": {
        "compoff_approved": ("कॉम्प-ऑफ मंजूर",
                             "{date} रोजी केलेल्या कामाबद्दलचा तुमचा कॉम्प-ऑफ ({days} दिवस) मंजूर झाला."),
        "compoff_rejected": ("कॉम्प-ऑफ मंजूर झाला नाही",
                             "{date} रोजी केलेल्या कामाबद्दलचा तुमचा कॉम्प-ऑफ ({days} दिवस) मंजूर झाला नाही."),
        "doc_verified": ("कागदपत्र तपासले", "{doc}: HR ने तपासून बरोबर ठरवले."),
        "doc_rejected": ("कागदपत्र स्वीकारले नाही", "{doc}: HR ते स्वीकारू शकले नाही. कृपया ॲपमध्ये ते पुन्हा जोडा."),
        "help_reply": ("तुमच्या तिकीट {number} वर उत्तर", "HR ने तुमच्या तिकिटावर उत्तर दिले आहे. वाचण्यासाठी उघडा."),
        "help_solved": ("तिकीट {number} सुटले",
                        "कसे वाटले ते सांगा (1–5), किंवा प्रश्न सुटला नसेल तर ते पुन्हा उघडा."),
        "help_waiting": ("तिकीट {number} वर तुमचे उत्तर हवे आहे",
                         "HR ला तुमच्याकडून काही माहिती हवी आहे. तिकीट उघडा."),
        "sign_request": ("सही करायचे कागदपत्र", "{doc} ({number})"),
        "sign_reminder": ("आठवण: सही करायचे कागदपत्र", "{doc} ({number})"),
        "discipline_letter": ('HR चे पत्र', "केस {number}: वाचण्यासाठी 'माझे केस' उघडा."),
        "discipline_hearing": ('सुनावणी: {when}', "केस {number}. माहितीसाठी 'माझे केस' उघडा."),
        "discipline_appeal_ends": ('अपीलचा शेवटचा दिवस', "केस {number}: अपील करण्यासाठी 'माझे केस' उघडा."),
        "sign_done": ("सर्वांनी सही केली", "{doc} ({number})"),
    },
    "ta": {
        "compoff_approved": ("மாற்று விடுப்பு அனுமதிக்கப்பட்டது",
                             "{date} அன்று செய்த வேலைக்கான உங்கள் மாற்று விடுப்பு ({days} நாள்) அனுமதிக்கப்பட்டது."),
        "compoff_rejected": ("மாற்று விடுப்பு நிராகரிக்கப்பட்டது",
                             "{date} அன்று செய்த வேலைக்கான உங்கள் மாற்று விடுப்பு ({days} நாள்) அனுமதிக்கப்படவில்லை."),
        "doc_verified": ("ஆவணம் சரிபார்க்கப்பட்டது", "{doc}: HR சரிபார்த்தது."),
        "doc_rejected": ("ஆவணம் ஏற்கப்படவில்லை", "{doc}: HR இதை ஏற்க முடியவில்லை. ஆப்பில் மீண்டும் சேர்க்கவும்."),
        "help_reply": ("உங்கள் டிக்கெட் {number}-க்குப் பதில்",
                       "உங்கள் டிக்கெட்டுக்கு HR பதில் சொன்னது. படிக்கத் திறக்கவும்."),
        "help_solved": ("டிக்கெட் {number} தீர்ந்தது",
                        "எப்படி இருந்தது எனச் சொல்லுங்கள் (1–5), தீரவில்லை என்றால் மீண்டும் திறக்கவும்."),
        "help_waiting": ("டிக்கெட் {number}-க்கு உங்கள் பதில் தேவை",
                         "HR-க்கு உங்களிடமிருந்து சில தகவல் தேவை. டிக்கெட்டைத் திறக்கவும்."),
        "sign_request": ("கையொப்பமிட ஒரு ஆவணம்", "{doc} ({number})"),
        "sign_reminder": ("நினைவூட்டல்: கையொப்பமிட ஒரு ஆவணம்", "{doc} ({number})"),
        "discipline_letter": ('HR-இடமிருந்து ஒரு கடிதம்', "வழக்கு {number}: படிக்க 'என் வழக்குகள்' திறக்கவும்."),
        "discipline_hearing": ('விசாரணை: {when}', "வழக்கு {number}. விவரங்களுக்கு 'என் வழக்குகள்' திறக்கவும்."),
        "discipline_appeal_ends": ('மேல்முறையீட்டுக்கு கடைசி நாள்', "வழக்கு {number}: மேல்முறையீடு செய்ய 'என் வழக்குகள்' திறக்கவும்."),
        "sign_done": ("எல்லோரும் கையொப்பமிட்டனர்", "{doc} ({number})"),
    },
    "te": {
        "compoff_approved": ("కాంప్-ఆఫ్ ఆమోదించారు", "{date}న చేసిన పనికి మీ కాంప్-ఆఫ్ ({days} రోజులు) ఆమోదించారు."),
        "compoff_rejected": ("కాంప్-ఆఫ్ తిరస్కరించారు",
                             "{date}న చేసిన పనికి మీ కాంప్-ఆఫ్ ({days} రోజులు) ఆమోదించలేదు."),
        "doc_verified": ("డాక్యుమెంట్ తనిఖీ అయింది", "{doc}: HR ధృవీకరించారు."),
        "doc_rejected": ("డాక్యుమెంట్ అంగీకరించలేదు",
                         "{doc}: HR దీన్ని అంగీకరించలేకపోయారు. దయచేసి యాప్‌లో మళ్లీ జోడించండి."),
        "help_reply": ("మీ టికెట్ {number}పై జవాబు", "మీ టికెట్‌పై HR జవాబు ఇచ్చారు. చదవడానికి తెరవండి."),
        "help_solved": ("టికెట్ {number} పరిష్కారమైంది",
                        "ఎలా జరిగిందో చెప్పండి (1–5), లేదా పరిష్కారం కాకపోతే మళ్లీ తెరవండి."),
        "help_waiting": ("టికెట్ {number}పై మీ జవాబు కావాలి", "HRకి మీ నుండి కొంత సమాచారం కావాలి. టికెట్ తెరవండి."),
        "sign_request": ("సంతకం చేయాల్సిన డాక్యుమెంట్", "{doc} ({number})"),
        "sign_reminder": ("గుర్తు: సంతకం చేయాల్సిన డాక్యుమెంట్", "{doc} ({number})"),
        "discipline_letter": ('HR నుండి ఒక లేఖ', "కేసు {number}: చదవడానికి 'నా కేసులు' తెరవండి."),
        "discipline_hearing": ('విచారణ: {when}', "కేసు {number}. వివరాల కోసం 'నా కేసులు' తెరవండి."),
        "discipline_appeal_ends": ('అప్పీల్\u200cకు చివరి రోజు', "కేసు {number}: అప్పీల్ చేయడానికి 'నా కేసులు' తెరవండి."),
        "sign_done": ("అందరూ సంతకం చేశారు", "{doc} ({number})"),
    },
    "kn": {
        "compoff_approved": ("ಕಾಂಪ್-ಆಫ್‌ಗೆ ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿದೆ",
                             "{date} ರಂದು ಮಾಡಿದ ಕೆಲಸಕ್ಕಾಗಿ ನಿಮ್ಮ ಕಾಂಪ್-ಆಫ್‌ಗೆ ({days} ದಿನ) ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿದೆ."),
        "compoff_rejected": ("ಕಾಂಪ್-ಆಫ್ ತಿರಸ್ಕರಿಸಲಾಗಿದೆ",
                             "{date} ರಂದು ಮಾಡಿದ ಕೆಲಸಕ್ಕಾಗಿ ನಿಮ್ಮ ಕಾಂಪ್-ಆಫ್‌ಗೆ ({days} ದಿನ) ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿಲ್ಲ."),
        "doc_verified": ("ದಾಖಲೆ ಪರಿಶೀಲಿಸಲಾಗಿದೆ", "{doc}: HR ಪರಿಶೀಲಿಸಿದ್ದಾರೆ."),
        "doc_rejected": ("ದಾಖಲೆ ಸ್ವೀಕರಿಸಲಾಗಿಲ್ಲ",
                         "{doc}: HR ಇದನ್ನು ಸ್ವೀಕರಿಸಲು ಆಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಆ್ಯಪ್‌ನಲ್ಲಿ ಮತ್ತೆ ಸೇರಿಸಿ."),
        "help_reply": ("ನಿಮ್ಮ ಟಿಕೆಟ್ {number} ಗೆ ಉತ್ತರ", "HR ನಿಮ್ಮ ಟಿಕೆಟ್‌ಗೆ ಉತ್ತರಿಸಿದ್ದಾರೆ. ಓದಲು ತೆರೆಯಿರಿ."),
        "help_solved": ("ಟಿಕೆಟ್ {number} ಪರಿಹಾರವಾಗಿದೆ",
                        "ಹೇಗಿತ್ತು ಎಂದು ತಿಳಿಸಿ (1–5), ಅಥವಾ ಪರಿಹಾರವಾಗದಿದ್ದರೆ ಮತ್ತೆ ತೆರೆಯಿರಿ."),
        "help_waiting": ("ಟಿಕೆಟ್ {number} ಗೆ ನಿಮ್ಮ ಉತ್ತರ ಬೇಕು", "HR ಗೆ ನಿಮ್ಮಿಂದ ಕೆಲವು ಮಾಹಿತಿ ಬೇಕು. ಟಿಕೆಟ್ ತೆರೆಯಿರಿ."),
        "sign_request": ("ಸಹಿ ಮಾಡಬೇಕಾದ ದಾಖಲೆ", "{doc} ({number})"),
        "sign_reminder": ("ಜ್ಞಾಪನೆ: ಸಹಿ ಮಾಡಬೇಕಾದ ದಾಖಲೆ", "{doc} ({number})"),
        "discipline_letter": ('HR ನಿಂದ ಒಂದು ಪತ್ರ', "ಪ್ರಕರಣ {number}: ಓದಲು 'ನನ್ನ ಪ್ರಕರಣಗಳು' ತೆರೆಯಿರಿ."),
        "discipline_hearing": ('ವಿಚಾರಣೆ: {when}', "ಪ್ರಕರಣ {number}. ವಿವರಗಳಿಗೆ 'ನನ್ನ ಪ್ರಕರಣಗಳು' ತೆರೆಯಿರಿ."),
        "discipline_appeal_ends": ('ಮೇಲ್ಮನವಿಗೆ ಕೊನೆಯ ದಿನ', "ಪ್ರಕರಣ {number}: ಮೇಲ್ಮನವಿ ಸಲ್ಲಿಸಲು 'ನನ್ನ ಪ್ರಕರಣಗಳು' ತೆರೆಯಿರಿ."),
        "sign_done": ("ಎಲ್ಲರೂ ಸಹಿ ಮಾಡಿದ್ದಾರೆ", "{doc} ({number})"),
    },
    "bn": {
        "compoff_approved": ("কম্প-অফ অনুমোদিত", "{date}-এর কাজের জন্য আপনার কম্প-অফ ({days} দিন) অনুমোদিত হয়েছে।"),
        "compoff_rejected": ("কম্প-অফ নামঞ্জুর", "{date}-এর কাজের জন্য আপনার কম্প-অফ ({days} দিন) অনুমোদন হয়নি।"),
        "doc_verified": ("ডকুমেন্ট যাচাই হয়েছে", "{doc}: HR যাচাই করেছে।"),
        "doc_rejected": ("ডকুমেন্ট গ্রহণ করা হয়নি", "{doc}: HR এটা গ্রহণ করতে পারেনি। অ্যাপে আবার যোগ করুন।"),
        "help_reply": ("আপনার টিকিট {number}-এ উত্তর", "HR আপনার টিকিটে উত্তর দিয়েছে। পড়তে খুলুন।"),
        "help_solved": ("টিকিট {number}-এর সমাধান হয়েছে", "কেমন হল জানান (1–5), বা সমাধান না হলে আবার খুলুন।"),
        "help_waiting": ("টিকিট {number}-এ আপনার উত্তর দরকার", "HR আপনার কাছ থেকে কিছু তথ্য চায়। টিকিটটা খুলুন।"),
        "sign_request": ("সই করার একটা ডকুমেন্ট", "{doc} ({number})"),
        "sign_reminder": ("রিমাইন্ডার: সই করার একটা ডকুমেন্ট", "{doc} ({number})"),
        "discipline_letter": ('HR-এর একটি চিঠি', "কেস {number}: পড়তে 'আমার কেস' খুলুন।"),
        "discipline_hearing": ('শুনানি: {when}', "কেস {number}। বিস্তারিত জানতে 'আমার কেস' খুলুন।"),
        "discipline_appeal_ends": ('আপিলের শেষ দিন', "কেস {number}: আপিল করতে 'আমার কেস' খুলুন।"),
        "sign_done": ("সবাই সই করেছেন", "{doc} ({number})"),
    },
    "ml": {
        "compoff_approved": ("കോമ്പ്-ഓഫ് അംഗീകരിച്ചു",
                             "{date}-ലെ ജോലിക്കുള്ള നിങ്ങളുടെ കോമ്പ്-ഓഫ് ({days} ദിവസം) അംഗീകരിച്ചു."),
        "compoff_rejected": ("കോമ്പ്-ഓഫ് നിരസിച്ചു",
                             "{date}-ലെ ജോലിക്കുള്ള നിങ്ങളുടെ കോമ്പ്-ഓഫ് ({days} ദിവസം) അംഗീകരിച്ചില്ല."),
        "doc_verified": ("ഡോക്യുമെന്റ് പരിശോധിച്ചു", "{doc}: HR പരിശോധിച്ച് ശരിയാണെന്ന് ഉറപ്പാക്കി."),
        "doc_rejected": ("ഡോക്യുമെന്റ് സ്വീകരിച്ചില്ല",
                         "{doc}: HR-ന് ഇത് സ്വീകരിക്കാനായില്ല. ദയവായി ആപ്പിൽ വീണ്ടും ചേർക്കൂ."),
        "help_reply": ("നിങ്ങളുടെ ടിക്കറ്റ് {number}-ന് മറുപടി",
                       "HR നിങ്ങളുടെ ടിക്കറ്റിന് മറുപടി നൽകി. വായിക്കാൻ തുറക്കൂ."),
        "help_solved": ("ടിക്കറ്റ് {number} പരിഹരിച്ചു",
                        "എങ്ങനെയുണ്ടായിരുന്നു എന്ന് പറയൂ (1–5), പരിഹരിച്ചില്ലെങ്കിൽ വീണ്ടും തുറക്കൂ."),
        "help_waiting": ("ടിക്കറ്റ് {number}-ൽ നിങ്ങളുടെ മറുപടി വേണം",
                         "HR-ന് നിങ്ങളിൽ നിന്ന് ചില വിവരങ്ങൾ വേണം. ടിക്കറ്റ് തുറക്കൂ."),
        "sign_request": ("ഒപ്പിടാൻ ഒരു ഡോക്യുമെന്റ്", "{doc} ({number})"),
        "sign_reminder": ("ഓർമ്മപ്പെടുത്തൽ: ഒപ്പിടാൻ ഒരു ഡോക്യുമെന്റ്", "{doc} ({number})"),
        "discipline_letter": ('HR-ൽ നിന്ന് ഒരു കത്ത്', "കേസ് {number}: വായിക്കാൻ 'എന്റെ കേസുകൾ' തുറക്കുക."),
        "discipline_hearing": ('ഹിയറിംഗ്: {when}', "കേസ് {number}. വിശദാംശങ്ങൾക്ക് 'എന്റെ കേസുകൾ' തുറക്കുക."),
        "discipline_appeal_ends": ('അപ്പീലിന് അവസാന ദിവസം', "കേസ് {number}: അപ്പീൽ നൽകാൻ 'എന്റെ കേസുകൾ' തുറക്കുക."),
        "sign_done": ("എല്ലാവരും ഒപ്പിട്ടു", "{doc} ({number})"),
    },
    "ur": {
        "compoff_approved": ("کمپ آف منظور", "{date} کے کام کے لیے آپ کا کمپ آف ({days} دن) منظور ہو گیا۔"),
        "compoff_rejected": ("کمپ آف منظور نہیں ہوا", "{date} کے کام کے لیے آپ کا کمپ آف ({days} دن) منظور نہیں ہوا۔"),
        "doc_verified": ("دستاویز چیک ہو گئی", "{doc}: HR نے تصدیق کر دی۔"),
        "doc_rejected": ("دستاویز قبول نہیں ہوئی",
                         "{doc}: HR اسے قبول نہیں کر سکا۔ براہ کرم ایپ میں دوبارہ شامل کریں۔"),
        "help_reply": ("آپ کے ٹکٹ {number} پر جواب", "HR نے آپ کے ٹکٹ پر جواب دیا ہے۔ پڑھنے کے لیے کھولیں۔"),
        "help_solved": ("ٹکٹ {number} حل ہو گیا", "بتائیں کیسا رہا (1–5)، یا حل نہ ہوا ہو تو دوبارہ کھولیں۔"),
        "help_waiting": ("ٹکٹ {number} پر آپ کا جواب چاہیے", "HR کو آپ سے کچھ معلومات چاہییں۔ ٹکٹ کھولیں۔"),
        "sign_request": ("دستخط کے لیے دستاویز", "{doc} ({number})"),
        "sign_reminder": ("یاد دہانی: دستخط کے لیے دستاویز", "{doc} ({number})"),
        "discipline_letter": ('HR کا خط', "کیس {number}: پڑھنے کے لیے 'میرے کیس' کھولیں۔"),
        "discipline_hearing": ('سماعت: {when}', "کیس {number}۔ تفصیل کے لیے 'میرے کیس' کھولیں۔"),
        "discipline_appeal_ends": ('اپیل کا آخری دن', "کیس {number}: اپیل کے لیے 'میرے کیس' کھولیں۔"),
        "sign_done": ("سب نے دستخط کر دیے", "{doc} ({number})"),
    },
}
# Phase 5: Payroll asks a new hire to check their details; a joiner's document is past its due date
for _lang, _texts in {
    "hi": {"payroll_details_check": ("अपने बैंक और आईडी विवरण जाँचें",
                                     "पेरोल अभी आपके बैंक या आईडी विवरण की पुष्टि नहीं कर सका। 'मेरी प्रोफ़ाइल' खोलें, "
                                     "विवरण जाँचें और कुछ गलत हो तो बदलाव भेजें।"),
           "doc_overdue": ("दस्तावेज़ की तारीख निकल गई", "{doc} {date} तक देना था। कृपया इसे 'मेरे दस्तावेज़' में भेजें।")},
    "ar": {"payroll_details_check": ("يرجى مراجعة بيانات البنك والهوية",
                                     "لم يتمكن قسم الرواتب من تأكيد بيانات البنك أو الهوية بعد. افتح «ملفي الشخصي» "
                                     "وراجعها وأرسل تعديلاً إذا كان هناك خطأ."),
           "doc_overdue": ("مستند تأخر موعده", "كان موعد تسليم {doc} في {date}. يرجى إرساله من «مستنداتي»."),},
    "mr": {"payroll_details_check": ("तुमचे बँक आणि आयडी तपशील तपासा",
                                     "पेरोल अजून तुमच्या बँक किंवा आयडी तपशिलांची खात्री करू शकले नाही. 'माझी प्रोफाइल' "
                                     "उघडा, तपशील तपासा आणि काही चुकीचे असल्यास बदल पाठवा."),
           "doc_overdue": ("कागदपत्राची मुदत संपली", "{doc} {date} पर्यंत द्यायचे होते. कृपया 'माझी कागदपत्रे' मध्ये पाठवा.")},
    "ta": {"payroll_details_check": ("உங்கள் வங்கி மற்றும் அடையாள விவரங்களைச் சரிபார்க்கவும்",
                                     "சம்பளப் பிரிவால் உங்கள் வங்கி அல்லது அடையாள விவரங்களை இன்னும் உறுதிப்படுத்த "
                                     "முடியவில்லை. 'என் சுயவிவரம்' திறந்து சரிபார்த்து, தவறு இருந்தால் மாற்றம் அனுப்புங்கள்."),
           "doc_overdue": ("ஆவணத்தின் கெடு கடந்துவிட்டது", "{doc} {date} அன்று தர வேண்டியது. 'என் ஆவணங்கள்' இல் அனுப்புங்கள்.")},
    "te": {"payroll_details_check": ("మీ బ్యాంక్ మరియు ఐడి వివరాలు తనిఖీ చేయండి",
                                     "పేరోల్ ఇంకా మీ బ్యాంక్ లేదా ఐడి వివరాలను నిర్ధారించలేకపోయింది. 'నా ప్రొఫైల్' తెరిచి "
                                     "వాటిని తనిఖీ చేసి, ఏదైనా తప్పు ఉంటే మార్పు పంపండి."),
           "doc_overdue": ("పత్రం గడువు దాటింది", "{doc} {date} నాటికి ఇవ్వాలి. దయచేసి 'నా పత్రాలు'లో పంపండి.")},
    "kn": {"payroll_details_check": ("ನಿಮ್ಮ ಬ್ಯಾಂಕ್ ಮತ್ತು ಐಡಿ ವಿವರಗಳನ್ನು ಪರಿಶೀಲಿಸಿ",
                                     "ವೇತನ ವಿಭಾಗಕ್ಕೆ ಇನ್ನೂ ನಿಮ್ಮ ಬ್ಯಾಂಕ್ ಅಥವಾ ಐಡಿ ವಿವರಗಳನ್ನು ದೃಢಪಡಿಸಲು ಆಗಿಲ್ಲ. 'ನನ್ನ "
                                     "ಪ್ರೊಫೈಲ್' ತೆರೆದು ಪರಿಶೀಲಿಸಿ, ಏನಾದರೂ ತಪ್ಪಿದ್ದರೆ ಬದಲಾವಣೆ ಕಳುಹಿಸಿ."),
           "doc_overdue": ("ದಾಖಲೆಯ ಗಡುವು ಮೀರಿದೆ", "{doc} ಅನ್ನು {date} ರೊಳಗೆ ನೀಡಬೇಕಿತ್ತು. ದಯವಿಟ್ಟು 'ನನ್ನ ದಾಖಲೆಗಳು' ನಲ್ಲಿ ಕಳುಹಿಸಿ.")},
    "bn": {"payroll_details_check": ("আপনার ব্যাংক ও আইডি তথ্য দেখে নিন",
                                     "পেরোল এখনও আপনার ব্যাংক বা আইডি তথ্য নিশ্চিত করতে পারেনি। 'আমার প্রোফাইল' খুলে দেখে "
                                     "নিন, কিছু ভুল থাকলে পরিবর্তন পাঠান।"),
           "doc_overdue": ("নথি জমার তারিখ পেরিয়ে গেছে", "{doc} {date}-এর মধ্যে দেওয়ার কথা ছিল। অনুগ্রহ করে 'আমার নথি'-তে পাঠান।")},
    "ml": {"payroll_details_check": ("നിങ്ങളുടെ ബാങ്ക്, ഐഡി വിവരങ്ങൾ പരിശോധിക്കുക",
                                     "നിങ്ങളുടെ ബാങ്ക് അല്ലെങ്കിൽ ഐഡി വിവരങ്ങൾ പേറോളിന് ഇതുവരെ ഉറപ്പാക്കാനായില്ല. 'എന്റെ "
                                     "പ്രൊഫൈൽ' തുറന്ന് പരിശോധിച്ച്, തെറ്റുണ്ടെങ്കിൽ മാറ്റം അയയ്ക്കുക."),
           "doc_overdue": ("രേഖയുടെ അവസാന തീയതി കഴിഞ്ഞു", "{doc} {date}-നകം നൽകേണ്ടതായിരുന്നു. ദയവായി 'എന്റെ രേഖകൾ'-ൽ അയയ്ക്കുക.")},
    "ur": {"payroll_details_check": ("اپنی بینک اور شناختی تفصیلات چیک کریں",
                                     "پے رول ابھی آپ کی بینک یا شناختی تفصیلات کی تصدیق نہیں کر سکا۔ 'میری پروفائل' کھولیں، "
                                     "تفصیلات چیک کریں اور کچھ غلط ہو تو تبدیلی بھیجیں۔"),
           "doc_overdue": ("دستاویز کی تاریخ گزر گئی", "{doc} {date} تک دینا تھا۔ براہ کرم اسے 'میری دستاویزات' میں بھیجیں۔")},
}.items():
    IN_APP[_lang].update(_texts)
DOC_LABELS = {
    "hi": {"passport": "पासपोर्ट", "visa": "वीज़ा", "residence_id": "रेज़िडेंस आईडी (एमिरेट्स आईडी / इक़ामा)",
           "work_permit": "वर्क परमिट", "labour_card": "लेबर कार्ड", "medical_insurance": "मेडिकल बीमा",
           "licence": "लाइसेंस", "other": "अन्य", "national_id": "पहचान पत्र (आधार / पैन / वोटर आईडी)",
           "driving_licence": "ड्राइविंग लाइसेंस", "forklift_licence": "फ़ोर्कलिफ़्ट लाइसेंस",
           "crane_licence": "क्रेन / होइस्ट लाइसेंस", "degree": "डिग्री / डिप्लोमा", "trade_certificate": "ट्रेड सर्टिफ़िकेट (आईटीआई ...)",
           "training_certificate": "ट्रेनिंग सर्टिफ़िकेट", "medical_fitness": "मेडिकल फ़िटनेस सर्टिफ़िकेट",
           "police_verification": "पुलिस वेरिफ़िकेशन"},
    "ar": {"passport": "جواز السفر", "visa": "التأشيرة", "residence_id": "بطاقة الإقامة (الهوية الإماراتية / الإقامة)",
           "work_permit": "تصريح العمل", "labour_card": "بطاقة العمل", "medical_insurance": "التأمين الطبي",
           "licence": "رخصة", "other": "أخرى", "national_id": "الهوية الوطنية", "driving_licence": "رخصة القيادة",
           "forklift_licence": "رخصة الرافعة الشوكية", "crane_licence": "رخصة الرافعة", "degree": "شهادة جامعية / دبلوم",
           "trade_certificate": "شهادة مهنية", "training_certificate": "شهادة تدريب",
           "medical_fitness": "شهادة اللياقة الطبية", "police_verification": "شهادة حسن السيرة"},
    "mr": {
        "passport": "पासपोर्ट",
        "visa": "व्हिसा",
        "residence_id": "रेसिडेन्स ID (Emirates ID / Iqama)",
        "work_permit": "वर्क परमिट",
        "labour_card": "लेबर कार्ड",
        "medical_insurance": "मेडिकल विमा",
        "licence": "लायसन्स",
        "other": "इतर",
        "national_id": "ओळखपत्र (Aadhaar / PAN / मतदार ओळखपत्र)",
        "driving_licence": "ड्रायव्हिंग लायसन्स",
        "forklift_licence": "फोर्कलिफ्ट लायसन्स",
        "crane_licence": "क्रेन / होइस्ट लायसन्स",
        "degree": "पदवी / डिप्लोमा",
        "trade_certificate": "ट्रेड सर्टिफिकेट (ITI, ...)",
        "training_certificate": "ट्रेनिंग सर्टिफिकेट",
        "medical_fitness": "मेडिकल फिटनेस सर्टिफिकेट",
        "police_verification": "पोलीस व्हेरिफिकेशन",
    },
    "ta": {
        "passport": "பாஸ்போர்ட்",
        "visa": "விசா",
        "residence_id": "குடியிருப்பு ID (Emirates ID / Iqama)",
        "work_permit": "வேலை அனுமதி (வொர்க் பர்மிட்)",
        "labour_card": "லேபர் கார்டு",
        "medical_insurance": "மருத்துவக் காப்பீடு",
        "licence": "லைசென்ஸ்",
        "other": "மற்றவை",
        "national_id": "தேசிய ID (Aadhaar / PAN / வாக்காளர் அட்டை)",
        "driving_licence": "ஓட்டுநர் உரிமம்",
        "forklift_licence": "ஃபோர்க்லிஃப்ட் லைசென்ஸ்",
        "crane_licence": "கிரேன் / ஹாய்ஸ்ட் லைசென்ஸ்",
        "degree": "பட்டம் / டிப்ளோமா",
        "trade_certificate": "தொழில் சான்றிதழ் (ITI, ...)",
        "training_certificate": "பயிற்சிச் சான்றிதழ்",
        "medical_fitness": "மருத்துவத் தகுதிச் சான்றிதழ்",
        "police_verification": "போலீஸ் சரிபார்ப்பு",
    },
    "te": {
        "passport": "పాస్‌పోర్ట్",
        "visa": "వీసా",
        "residence_id": "నివాస ID (Emirates ID / Iqama)",
        "work_permit": "వర్క్ పర్మిట్",
        "labour_card": "లేబర్ కార్డ్",
        "medical_insurance": "మెడికల్ ఇన్సూరెన్స్",
        "licence": "లైసెన్స్",
        "other": "ఇతరం",
        "national_id": "జాతీయ ID (Aadhaar / PAN / ఓటర్ ID)",
        "driving_licence": "డ్రైవింగ్ లైసెన్స్",
        "forklift_licence": "ఫోర్క్‌లిఫ్ట్ లైసెన్స్",
        "crane_licence": "క్రేన్ / హాయిస్ట్ లైసెన్స్",
        "degree": "డిగ్రీ / డిప్లొమా",
        "trade_certificate": "ట్రేడ్ సర్టిఫికెట్ (ITI, ...)",
        "training_certificate": "శిక్షణ సర్టిఫికెట్",
        "medical_fitness": "మెడికల్ ఫిట్‌నెస్ సర్టిఫికెట్",
        "police_verification": "పోలీస్ వెరిఫికేషన్",
    },
    "kn": {
        "passport": "ಪಾಸ್‌ಪೋರ್ಟ್",
        "visa": "ವೀಸಾ",
        "residence_id": "ನಿವಾಸ ID (Emirates ID / Iqama)",
        "work_permit": "ವರ್ಕ್ ಪರ್ಮಿಟ್",
        "labour_card": "ಲೇಬರ್ ಕಾರ್ಡ್",
        "medical_insurance": "ವೈದ್ಯಕೀಯ ವಿಮೆ",
        "licence": "ಲೈಸೆನ್ಸ್",
        "other": "ಇತರೆ",
        "national_id": "ರಾಷ್ಟ್ರೀಯ ID (Aadhaar / PAN / ಮತದಾರರ ID)",
        "driving_licence": "ಡ್ರೈವಿಂಗ್ ಲೈಸೆನ್ಸ್",
        "forklift_licence": "ಫೋರ್ಕ್‌ಲಿಫ್ಟ್ ಲೈಸೆನ್ಸ್",
        "crane_licence": "ಕ್ರೇನ್ / ಹಾಯ್ಸ್ಟ್ ಲೈಸೆನ್ಸ್",
        "degree": "ಪದವಿ / ಡಿಪ್ಲೊಮಾ",
        "trade_certificate": "ಟ್ರೇಡ್ ಪ್ರಮಾಣಪತ್ರ (ITI, ...)",
        "training_certificate": "ತರಬೇತಿ ಪ್ರಮಾಣಪತ್ರ",
        "medical_fitness": "ವೈದ್ಯಕೀಯ ಫಿಟ್‌ನೆಸ್ ಪ್ರಮಾಣಪತ್ರ",
        "police_verification": "ಪೊಲೀಸ್ ಪರಿಶೀಲನೆ",
    },
    "bn": {
        "passport": "পাসপোর্ট",
        "visa": "ভিসা",
        "residence_id": "রেসিডেন্স ID (Emirates ID / Iqama)",
        "work_permit": "ওয়ার্ক পারমিট",
        "labour_card": "লেবার কার্ড",
        "medical_insurance": "মেডিক্যাল ইনসিওরেন্স",
        "licence": "লাইসেন্স",
        "other": "অন্যান্য",
        "national_id": "জাতীয় ID (Aadhaar / PAN / ভোটার কার্ড)",
        "driving_licence": "ড্রাইভিং লাইসেন্স",
        "forklift_licence": "ফর্কলিফট লাইসেন্স",
        "crane_licence": "ক্রেন / হয়েস্ট লাইসেন্স",
        "degree": "ডিগ্রি / ডিপ্লোমা",
        "trade_certificate": "ট্রেড সার্টিফিকেট (ITI, ...)",
        "training_certificate": "ট্রেনিং সার্টিফিকেট",
        "medical_fitness": "মেডিক্যাল ফিটনেস সার্টিফিকেট",
        "police_verification": "পুলিশ ভেরিফিকেশন",
    },
    "ml": {
        "passport": "പാസ്പോർട്ട്",
        "visa": "വിസ",
        "residence_id": "റെസിഡൻസ് ID (Emirates ID / Iqama)",
        "work_permit": "വർക്ക് പെർമിറ്റ്",
        "labour_card": "ലേബർ കാർഡ്",
        "medical_insurance": "മെഡിക്കൽ ഇൻഷുറൻസ്",
        "licence": "ലൈസൻസ്",
        "other": "മറ്റുള്ളവ",
        "national_id": "തിരിച്ചറിയൽ രേഖ (Aadhaar / PAN / വോട്ടർ ID)",
        "driving_licence": "ഡ്രൈവിംഗ് ലൈസൻസ്",
        "forklift_licence": "ഫോർക്ക്‌ലിഫ്റ്റ് ലൈസൻസ്",
        "crane_licence": "ക്രെയിൻ / ഹോയിസ്റ്റ് ലൈസൻസ്",
        "degree": "ഡിഗ്രി / ഡിപ്ലോമ",
        "trade_certificate": "ട്രേഡ് സർട്ടിഫിക്കറ്റ് (ITI, ...)",
        "training_certificate": "പരിശീലന സർട്ടിഫിക്കറ്റ്",
        "medical_fitness": "മെഡിക്കൽ ഫിറ്റ്നസ് സർട്ടിഫിക്കറ്റ്",
        "police_verification": "പോലീസ് വെരിഫിക്കേഷൻ",
    },
    "ur": {
        "passport": "پاسپورٹ",
        "visa": "ویزا",
        "residence_id": "رہائشی ID (Emirates ID / Iqama)",
        "work_permit": "ورک پرمٹ",
        "labour_card": "لیبر کارڈ",
        "medical_insurance": "میڈیکل انشورنس",
        "licence": "لائسنس",
        "other": "دیگر",
        "national_id": "قومی ID (Aadhaar / PAN / ووٹر ID)",
        "driving_licence": "ڈرائیونگ لائسنس",
        "forklift_licence": "فورک لفٹ لائسنس",
        "crane_licence": "کرین / ہوسٹ لائسنس",
        "degree": "ڈگری / ڈپلوما",
        "trade_certificate": "ٹریڈ سرٹیفکیٹ (ITI، ...)",
        "training_certificate": "ٹریننگ سرٹیفکیٹ",
        "medical_fitness": "میڈیکل فٹنس سرٹیفکیٹ",
        "police_verification": "پولیس ویریفکیشن",
    },
}
_MONTHS_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTHS = {"hi": ["जन॰", "फ़र॰", "मार्च", "अप्रैल", "मई", "जून", "जुल॰", "अग॰", "सित॰", "अक्तू॰", "नव॰", "दिस॰"],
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
_MONTH_RE = re.compile(r"\b(" + "|".join(_MONTHS_EN) + r")\b")


def local_months(text: str, lang: str) -> str:
    """"29 Dec" -> "29 दिस॰" / "29 ديسمبر" (29 A)."""
    names = MONTHS.get(lang)
    return _MONTH_RE.sub(lambda m: names[_MONTHS_EN.index(m.group(1))], text) if names else text


def in_app(db: Session, employee_id: int, event: str, title: str, message: str | None,
           params: dict) -> tuple[str, str | None]:
    """The notification's title and text in the employee's language (English stays as given).
    params["note"]: a free note (a reason) kept after the text."""
    emp = db.get(Employee, employee_id)
    lang = emp.language if emp is not None else None
    if lang not in TITLES:
        return title, message
    p = {"name": (emp.name or "").split(" ")[0], **{k: v for k, v in params.items() if k != "note"}}
    if "kind" in p and event.startswith("leave_"):
        p["kind"] = leave_kind(str(p["kind"]), lang, db)
    if "doc_kind" in p:
        p["doc"] = DOC_LABELS[lang].get(str(p["doc_kind"]), p.get("doc") or p["doc_kind"])
    if event in IN_APP[lang]:
        t_tpl, x_tpl = IN_APP[lang][event]
        out_t, out_x = t_tpl, x_tpl
        for k, v in p.items():
            out_t, out_x = out_t.replace("{" + k + "}", str(v)), out_x.replace("{" + k + "}", str(v))
        out_t, out_x = local_months(out_t, lang), local_months(out_x, lang)
    elif event in TITLES[lang] and event in TEXTS.get(lang, {}):
        out_t, out_x = TITLES[lang][event], render(event, lang, p)
    else:
        return title, message
    if "{" in out_t + out_x:                # a value the template needs is missing: keep the English
        return title, message
    return out_t, out_x + (f" — {params['note']}" if params.get("note") else "")


def render(event: str, lang: str, params: dict) -> str:
    text = TEXTS.get(lang, TEXTS["en"]).get(event) or TEXTS["en"][event]
    for k, v in params.items():
        text = text.replace("{" + k + "}", local_months(str(v), lang) if k not in ("code", "link") else str(v))
    return text


def leave_kind(kind: str, lang: str, db: Session | None = None) -> str:
    words = LEAVE_KINDS.get(lang, LEAVE_KINDS["en"])
    if kind in words or db is None:
        return words.get(kind, kind)
    from app.services import leave_types                   # 38 A: HR's own type, by its name there
    return leave_types.short_label(db, kind, lang)


# ─────────────────────────────────────────────────────────────── sending

def _channel_for(db: Session, cfg: dict, wanted: str | None = None, event: str | None = None) -> str | None:
    """The channel to use: the one asked for (or the settings' channel) if it can be sent now, else the
    other one (roadmap 23: e.g. WhatsApp not set up, SMS through the phone). When neither can but a
    provider was chosen (keys missing), the asked one, so the log shows "failed: ... not set".
    None only when messaging is off."""
    first = wanted or cfg.get("channel") or "whatsapp"
    for ch in (first, "sms" if first == "whatsapp" else "whatsapp"):
        p = provider_for(db, ch, cfg)
        if p == "india" and event is not None and event not in DLT_EVENTS and event != "test":
            continue                       # roadmap 24: only the codes are registered on DLT
        if p:
            return ch
    if cfg.get("provider") != "off":
        return first                       # a provider chosen without its keys: the log says what is missing
    via = cfg.get("sms_via")
    if via == "android" or (via == "india" and (event is None or event in DLT_EVENTS or event == "test")):
        return "sms"                       # the SMS way chosen without its keys: the same
    return None


def _provider_or_chosen(db: Session, cfg: dict, channel: str) -> str:
    """Who sends it; when nobody can, the one that was chosen (its deliver says what is missing)."""
    p = provider_for(db, channel, cfg)
    if p:
        return p
    if channel == "sms" and cfg.get("sms_via") in ("android", "india"):
        return cfg["sms_via"]
    return cfg.get("provider") or "off"


def notify_employee(db: Session, employee: Employee | None, event: str, background: bool = True,
                    client=None, channel: str | None = None, **params) -> MessageLog | None:
    """Record (and, with a real provider, send) the event's message to the employee.
    Never raises: a message problem must not undo what the HR action did.
    `client`: an HTTP client to use instead of httpx (tests pass a fake one)."""
    try:
        cfg = settings_of(db)
        channel = _channel_for(db, cfg, channel, event)
        if employee is None or channel is None:
            return None
        if event != "test" and not cfg["events"].get(event):
            return None
        if event != "test" and not employee.whatsapp_opt_in:
            return None
        from app.services import org_scope
        ent = org_scope.entity_of(db, employee)
        to = e164(employee.phone, ent.country if ent else None)
        if not to:
            return None
        lang = employee.language if employee.language in TEXTS else "en"
        params = {"name": (employee.name or "").split(" ")[0], **params}
        provider = _provider_or_chosen(db, cfg, channel)
        template = (cfg["templates"].get(event) or f"hrms_{event}") if channel == "whatsapp" else None
        if event == "test" and provider == "meta":
            template = "hello_world"            # roadmap 23: Meta's pre-approved template works on day one
        log = MessageLog(employee_id=employee.id, channel=channel, to=to, event=event, language=lang,
                         template=template, body=render(event, lang, params), provider=provider, status="queued")
        db.add(log)
        db.commit()
        db.refresh(log)
        if cfg["provider"] == "test":
            log.status, log.sent_at = "test", datetime.utcnow()
            db.commit()
            return log
        values = [str(params.get(k, "")) for k in EVENT_PARAMS.get(event, [])]
        if background:
            _deliver_later(log.id, values)
        else:
            deliver(db, log, values, client=client)
        return log
    except Exception as err:          # noqa: BLE001
        db.rollback()
        print(f"[MESSAGING] {event} for employee {getattr(employee, 'id', None)} not sent: {err}")
        return None


def why_not(db: Session, employee: Employee | None, event: str) -> str | None:
    """§75: why notify_employee would send nothing for this event (None: it would send)."""
    cfg = settings_of(db)
    if employee is None:
        return "No such person"
    if _channel_for(db, cfg, None, event) is None:
        return "WhatsApp / SMS is off"
    if event != "test" and not cfg["events"].get(event):
        return "This message is switched off (Messaging)"
    if event != "test" and not employee.whatsapp_opt_in:
        return "Did not say yes to WhatsApp / SMS"
    from app.services import org_scope
    ent = org_scope.entity_of(db, employee)
    if not e164(employee.phone, ent.country if ent else None):
        return "No mobile number"
    return None


def notify_phone(db: Session, phone: str | None, country: str | None, event: str, *, lang: str = "en",
                 candidate_id: int | None = None, background: bool = True, client=None,
                 channel: str | None = None, **params) -> MessageLog | None:
    """Phase 11 B: a message to someone who is not an employee yet (a candidate).
    Like notify_employee: never raises. An OTP's code is masked in the log unless the
    provider is "test" (the demo / test stack shows it so it can be typed in)."""
    try:
        cfg = settings_of(db)
        channel = _channel_for(db, cfg, channel, event)
        if channel is None:
            return None
        if event not in ALWAYS and not cfg["events"].get(event, True):
            return None
        to = e164(phone, country)
        if not to:
            return None
        lang = lang if lang in TEXTS else "en"
        body = render(event, lang, params)
        shown = body if cfg["provider"] == "test" or "code" not in params else body.replace(str(params["code"]), "••••••")
        log = MessageLog(candidate_id=candidate_id, channel=channel, to=to, event=event, language=lang,
                         template=(cfg["templates"].get(event) or f"hrms_{event}") if channel == "whatsapp" else None,
                         body=shown, provider=_provider_or_chosen(db, cfg, channel), status="queued")
        db.add(log)
        db.commit()
        db.refresh(log)
        if cfg["provider"] == "test":
            log.status, log.sent_at = "test", datetime.utcnow()
            db.commit()
            return log
        values = [str(params.get(k, "")) for k in EVENT_PARAMS.get(event, [])]
        if background:
            _deliver_later(log.id, values, body)
        else:
            deliver(db, log, values, client=client, body=body)
        return log
    except Exception as err:          # noqa: BLE001
        db.rollback()
        print(f"[MESSAGING] {event} for candidate {candidate_id} not sent: {err}")
        return None


def notify_email(db: Session, to: str, event: str, subject: str, text: str, *, lang: str = "en",
                 candidate_id: int | None = None, employee_id: int | None = None, code: str | None = None,
                 attachments: list | None = None) -> MessageLog:
    """An e-mail through SMTP, logged like the phone messages; the "test" provider only logs it. A code in the text
    is masked in the log outside test. The caller reads log.status: test / sent / failed."""
    import html as html_lib
    test = settings_of(db)["provider"] == "test"
    shown = text if test or not code else text.replace(code, "••••••")
    log = MessageLog(candidate_id=candidate_id, employee_id=employee_id, channel="email", to=to, event=event,
                     language=lang, body=shown, provider="test" if test else "smtp", status="queued")
    db.add(log)
    db.commit()
    if test:
        log.status, log.sent_at = "test", datetime.utcnow()
    else:
        from app.services.alert_service import _send_email
        ok = _send_email(to, subject, "<p>" + html_lib.escape(text).replace("\n", "<br/>") + "</p>", attachments)
        log.status, log.sent_at = ("sent", datetime.utcnow()) if ok else ("failed", None)
        if not ok:
            log.error = "SMTP not configured or the send failed"
    db.commit()
    return log


def email_many_later(addresses: list[str], subject: str, body: str) -> None:
    """E-mail copies go out after the answer, one by one: 5,000 of them never hold the request open (an announcement,
    Phase 5's welcome notice). `body` is HTML the caller escaped."""
    import threading

    from app.services.alert_service import _send_email

    def work():
        for to in addresses:
            try:
                _send_email(to, subject, body)
            except Exception as err:  # noqa: BLE001  (one bad address never stops the rest)
                print(f"[ANNOUNCEMENT] e-mail to {to[:3]}… failed: {err}")
    threading.Thread(target=work, daemon=True, name="announcement-mail").start()


def mail_addresses(people) -> list[str]:
    """The real e-mail addresses of these people (not the made-up ones of people without e-mail)."""
    from app.models.employee import NO_EMAIL_DOMAIN
    return [e.email for e in people if e.email and not e.email.lower().endswith("@" + NO_EMAIL_DOMAIN)]


def _deliver_later(log_id: int, values: list[str], body: str | None = None) -> None:
    def work():
        from app.core.database import SessionLocal
        db = SessionLocal()
        try:
            log = db.query(MessageLog).execution_options(skip_scope=True).filter(MessageLog.id == log_id).first()
            if log is not None:
                deliver(db, log, values, body=body)
        finally:
            db.close()
    threading.Thread(target=work, daemon=True, name=f"message-{log_id}").start()


def deliver(db: Session, log: MessageLog, values: list[str], client: httpx.Client | None = None,
            body: str | None = None) -> MessageLog:
    """Send one queued message through its provider; the result is saved on the log.
    `body`: the text to send when the log keeps a masked copy (a one-time code)."""
    cfg = settings_of(db)
    http = client or httpx
    try:
        if log.provider == "meta":
            token = _secret(db, META_TOKEN)
            pid = cfg["meta"].get("phone_number_id")
            if not token or not pid:
                raise RuntimeError("The WhatsApp Cloud API token or phone number id is not set")
            components = [{"type": "body", "parameters": [{"type": "text", "text": v} for v in values]}] if values else []
            if log.event in META_AUTH_EVENTS and values:
                # Meta "Authentication" templates carry the code twice: in the text and in the
                # "Copy code" button (sub_type url, index 0). Without it Meta refuses the message.
                components.append({"type": "button", "sub_type": "url", "index": "0",
                                   "parameters": [{"type": "text", "text": values[-1]}]})
            tpl = {"name": log.template, "language": {"code": log.language}}
            if log.template == "hello_world":          # roadmap 23: Meta's own test template (no values)
                tpl["language"] = {"code": "en_US"}
            elif components:
                tpl["components"] = components
            body = {"messaging_product": "whatsapp", "to": log.to.lstrip("+"), "type": "template", "template": tpl}
            from app.core.config import settings as app_settings
            base = app_settings.META_GRAPH_URL.rstrip("/")
            r = http.post(f"{base}/{cfg['meta'].get('api_version') or 'v26.0'}/{pid}/messages",
                          headers={"Authorization": f"Bearer {token}"}, json=body, timeout=TIMEOUT)
            data = r.json() if r.content else {}
            if r.status_code >= 400:
                err = data.get("error") or {}
                detail = (err.get("error_data") or {}).get("details")
                raise RuntimeError(f"Meta {err.get('code') or r.status_code}: {err.get('message') or 'HTTP error'}"
                                   + (f" ({detail})" if detail else ""))
            log.provider_id = ((data.get("messages") or [{}])[0]).get("id")
        elif log.provider == "twilio":
            token, sid = _secret(db, TWILIO_TOKEN), cfg["twilio"].get("account_sid")
            sender = cfg["twilio"].get("from_whatsapp" if log.channel == "whatsapp" else "from_sms")
            if not token or not sid or not sender:
                raise RuntimeError("The Twilio account SID, token or sending number is not set")
            wa = log.channel == "whatsapp"
            from app.core.config import settings as app_settings
            form = {"To": f"whatsapp:{log.to}" if wa else log.to,
                    "From": f"whatsapp:{sender}" if wa and not sender.startswith("whatsapp:") else sender}
            content = (cfg["twilio"].get("content_sids") or {}).get(f"{log.event}:{log.language}") if wa else None
            if content:                    # an approved WhatsApp template: works outside the 24-hour window
                form["ContentSid"] = content
                form["ContentVariables"] = json.dumps({str(i + 1): v for i, v in enumerate(values)})
            else:
                form["Body"] = body or log.body
            r = http.post(f"{app_settings.TWILIO_API_URL.rstrip('/')}/2010-04-01/Accounts/{sid}/Messages.json",
                          auth=(sid, token), data=form, timeout=TIMEOUT)
            data = r.json() if r.content else {}
            if r.status_code >= 400:
                raise RuntimeError(f"Twilio {data.get('code') or r.status_code}: {data.get('message') or 'HTTP error'}")
            log.provider_id = data.get("sid")
        elif log.provider == "android":
            log.provider_id = _android_send(db, cfg, log, body or log.body, http)
        elif log.provider == "india":
            log.provider_id = _india_send(db, cfg, log, body or log.body, values, http) or None
        else:
            raise RuntimeError(f"Unknown provider {log.provider}")
        log.status, log.error, log.sent_at = "sent", None, datetime.utcnow()
    except Exception as err:          # noqa: BLE001
        log.status, log.error = "failed", str(err)[:300]
    db.commit()
    return log


# ─────────────────────────────────────────────────────────────── one-time codes (roadmap 17)

def android_ready(db: Session, cfg: dict | None = None) -> bool:
    a = (cfg or settings_of(db)).get("android") or {}
    return bool(a.get("url") and a.get("username") and has_secret(db, ANDROID_PASSWORD))


def provider_for(db: Session, channel: str, cfg: dict | None = None) -> str | None:
    """Roadmap 23: who sends this channel now: test / meta / twilio / android, or None (can't)."""
    cfg = cfg or settings_of(db)
    p = cfg.get("provider")
    if p == "test":
        return "test"
    if channel == "sms":
        via = cfg.get("sms_via") or "provider"
        if via == "android":
            return "android" if android_ready(db, cfg) else None
        if via == "india":
            return "india" if india_ready(db, cfg) else None
        if via == "off":
            return None
    if p == "meta":
        ok = channel == "whatsapp" and bool((cfg.get("meta") or {}).get("phone_number_id")) \
            and has_secret(db, META_TOKEN)
        return "meta" if ok else None
    if p == "twilio":
        tw = cfg.get("twilio") or {}
        if not tw.get("account_sid") or not has_secret(db, TWILIO_TOKEN):
            return None
        return "twilio" if tw.get("from_whatsapp" if channel == "whatsapp" else "from_sms") else None
    return None


def phone_channels(db: Session, cfg: dict | None = None) -> list[str]:
    """The phone channels that can be used now, WhatsApp first. "test" can "use" both."""
    cfg = cfg or settings_of(db)
    return [c for c in ("whatsapp", "sms") if provider_for(db, c, cfg)]


def _code_log(db: Session, cfg: dict, employee_id: int | None, channel: str, to: str, event: str, lang: str,
              shown: str) -> MessageLog:
    log = MessageLog(employee_id=employee_id, channel=channel, to=to, event=event, language=lang,
                     template=(cfg["templates"].get(event) or f"hrms_{event}") if channel == "whatsapp" else None,
                     body=shown, provider=provider_for(db, channel, cfg) or cfg["provider"], status="queued")
    db.add(log)
    db.commit()
    db.refresh(log)
    return log


def _deliver_chain(db: Session, log: MessageLog, rest: list[str], values: list[str], body: str,
                   client=None, after=None) -> MessageLog:
    """Deliver; when the provider refuses, the next channel (WhatsApp, then SMS) gets its own log row."""
    cfg = settings_of(db)
    deliver(db, log, values, client=client, body=body)
    for channel in rest:
        if log.status != "failed":
            break
        log = _code_log(db, cfg, log.employee_id, channel, log.to, log.event, log.language, log.body)
        deliver(db, log, values, client=client, body=body)
    if after:
        try:
            after(db, log)
        except Exception:          # noqa: BLE001
            db.rollback()
    return log



def _together_result(logs: list[MessageLog]) -> str:
    """The channel a code went on, for the code row: "both" when more than one phone channel took it."""
    ok = [m.channel for m in logs if m.status != "failed"]
    return "both" if len(ok) > 1 else (ok[0] if ok else logs[-1].channel)


def _send_together(db: Session, cfg: dict, usable: list[str], to: str, event: str, lang: str, body: str,
                   shown: str, code: str, employee_id, background: bool, client, after) -> MessageLog:
    """Roadmap 19: one log row per phone channel, each delivered on its own (a failed one is not re-sent)."""
    from types import SimpleNamespace
    logs = [_code_log(db, cfg, employee_id, ch, to, event, lang, shown) for ch in usable]
    first = logs[0]
    if cfg["provider"] == "test":
        for m in logs:
            m.status, m.sent_at = "test", datetime.utcnow()
        db.commit()
        first.channel_summary = "both"
        return first

    def run(sess, rows):
        for m in rows:
            try:
                deliver(sess, m, [code], client=client, body=body)
            except Exception as err:          # noqa: BLE001  (one channel failing never stops the other)
                sess.rollback()
                print(f"[MESSAGING] {event} on {m.channel} not sent: {err}")
        if after:
            try:
                after(sess, SimpleNamespace(channel=_together_result(rows)))
            except Exception:          # noqa: BLE001
                sess.rollback()

    first.channel_summary = "both"
    if not background:
        run(db, logs)
        first.channel_summary = _together_result(logs)
        return first
    ids = [m.id for m in logs]

    def work():
        from app.core.database import SessionLocal
        s = SessionLocal()
        try:
            rows = (s.query(MessageLog).execution_options(skip_scope=True).filter(MessageLog.id.in_(ids))
                    .order_by(MessageLog.id).all())
            if rows:
                run(s, rows)
        finally:
            s.close()
    threading.Thread(target=work, daemon=True, name=f"code-{ids[0]}").start()
    return first

def send_code(db: Session, to: str | None, event: str, code: str, *, employee_id: int | None = None,
              lang: str = "en", channels=("whatsapp", "sms"), background: bool = True, client=None,
              after=None, together: bool = False) -> MessageLog | None:
    """A one-time code (login_code / reset_code) to a phone: WhatsApp first, SMS when WhatsApp fails
    or isn't set up (in the order of `channels`). Always sent (the person asked for it); the code is
    masked in the log except with the "test" provider. `after(db, final_log)` runs once delivery is
    over (in the background thread when `background`). Never raises; None when nothing could be sent.
    `together` (roadmap 19): the same code on EVERY usable phone channel at once (WhatsApp AND SMS),
    one log row each, no fallback chain; `after` then gets a log whose channel is "both" when more
    than one went (or the one that went). The first row is returned, its channel already "both"."""
    try:
        cfg = settings_of(db)
        usable = [c for c in channels if c in phone_channels(db, cfg)]
        if not to or not usable:
            return None
        lang = lang if lang in TEXTS else "en"
        body = render(event, lang, {"code": code})
        shown = body if cfg["provider"] == "test" else body.replace(code, "••••••")
        if together and len(usable) > 1:
            return _send_together(db, cfg, usable, to, event, lang, body, shown, code, employee_id,
                                  background, client, after)
        log = _code_log(db, cfg, employee_id, usable[0], to, event, lang, shown)
        if cfg["provider"] == "test":
            log.status, log.sent_at = "test", datetime.utcnow()
            db.commit()
            return log
        values = [code]
        if not background:
            return _deliver_chain(db, log, usable[1:], values, body, client=client, after=after)
        log_id, rest = log.id, usable[1:]

        def work():
            from app.core.database import SessionLocal
            s = SessionLocal()
            try:
                row = s.query(MessageLog).execution_options(skip_scope=True).filter(MessageLog.id == log_id).first()
                if row is not None:
                    _deliver_chain(s, row, rest, values, body, after=after)
            finally:
                s.close()
        threading.Thread(target=work, daemon=True, name=f"code-{log_id}").start()
        return log
    except Exception as err:          # noqa: BLE001
        db.rollback()
        print(f"[MESSAGING] {event} not sent: {err}")
        return None


# ─────────────────────────────────────────────────────────────── roadmap 23: the SMS phone

ANDROID_FAILED = {"Failed", "Cancelled"}


def _android_auth(db: Session, cfg: dict) -> tuple[str, tuple[str, str]]:
    a = cfg.get("android") or {}
    pw = _secret(db, ANDROID_PASSWORD)
    url = (a.get("url") or "").strip().rstrip("/")
    if not url or not a.get("username") or not pw:
        raise RuntimeError("The SMS phone's address, username or password is not set (Messaging page)")
    return url, (a["username"], pw)


def android_over_limit(db: Session, cfg: dict) -> str | None:
    """The SIM's safety limits (roadmap 23): a reason when one more SMS would go over, else None."""
    from datetime import timedelta
    a = cfg.get("android") or {}
    now = datetime.utcnow()
    q = db.query(MessageLog.id).filter(MessageLog.provider == "android",
                                       MessageLog.status.in_(("sent", "delivered")))
    per_min, per_day = int(a.get("limit_minute") or 20), int(a.get("limit_day") or 300)
    if q.filter(MessageLog.sent_at >= now - timedelta(minutes=1)).count() >= per_min:
        return f"The SMS phone's limit ({per_min} a minute) is reached; try again in a minute"
    if q.filter(MessageLog.sent_at >= now - timedelta(days=1)).count() >= per_day:
        return f"The SMS phone's limit ({per_day} a day) is reached"
    return None


def _tell_hr_once(db: Session, title: str, text: str) -> None:
    """One notification an hour at most to HR about the SMS phone."""
    from datetime import timedelta
    from app.models.notification import Notification
    from app.services import notification_service
    since = datetime.utcnow() - timedelta(hours=1)
    if db.query(Notification.id).filter(Notification.title == title, Notification.created_at >= since).first():
        return
    for h in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True).all():  # noqa: E712
        notification_service.notify(db, h.id, title, text, category="general", link="/messaging", commit=False)
    db.commit()


def _android_send(db: Session, cfg: dict, log: MessageLog, text: str, http) -> str:
    """POST the SMS to the phone; its message id. Raises with a plain reason."""
    url, auth = _android_auth(db, cfg)
    over = android_over_limit(db, cfg)
    if over:
        raise RuntimeError(over)
    mid = f"hrms-{log.id}"
    payload = {"id": mid, "textMessage": {"text": text}, "phoneNumbers": [log.to], "withDeliveryReport": True}
    try:
        r = http.post(f"{url}/messages", auth=auth, json=payload, timeout=TIMEOUT)
        if r.status_code in (404, 405):                              # older app versions: /message
            r = http.post(f"{url}/message", auth=auth, json=payload, timeout=TIMEOUT)
    except httpx.HTTPError as err:
        _tell_hr_once(db, "The SMS phone is not answering",
                      "SMS can't be sent: the phone with SMS Gateway didn't answer. Check it is on, the app is "
                      "running and it is on the same network. Codes still go by WhatsApp / email.")
        raise RuntimeError(f"The SMS phone didn't answer ({type(err).__name__}): is it on, with the app "
                           "running, on the same network?")
    try:
        data = r.json() if r.content else {}
    except ValueError:
        data = {}
    if r.status_code == 401:
        raise RuntimeError("The SMS phone refused the username / password (Messaging page)")
    if r.status_code >= 400:
        raise RuntimeError(f"SMS phone {r.status_code}: {data.get('message') or r.text[:120] or 'error'}")
    if data.get("state") in ANDROID_FAILED:
        rec = (data.get("recipients") or [{}])[0]
        raise RuntimeError(f"The SMS phone could not send it: {rec.get('error') or data.get('state')}")
    return str(data.get("id") or mid)


def refresh_android(db: Session, client=None, limit: int = 100) -> int:
    """Read back the state of SMS handed to the phone in the last day: delivered / failed. The count
    changed. Never raises (a phone that is off is tried again next time)."""
    from datetime import timedelta
    cfg = settings_of(db)
    if not android_ready(db, cfg):
        return 0
    try:
        url, auth = _android_auth(db, cfg)
    except RuntimeError:
        return 0
    http = client or httpx
    changed = 0
    rows = (db.query(MessageLog).filter(MessageLog.provider == "android", MessageLog.status == "sent",
                                        MessageLog.provider_id.isnot(None),
                                        MessageLog.sent_at >= datetime.utcnow() - timedelta(days=1))
            .order_by(MessageLog.id.desc()).limit(limit).all())
    for log in rows:
        try:
            r = http.get(f"{url}/messages/{log.provider_id}", auth=auth, timeout=TIMEOUT)
            if r.status_code in (404, 405):
                r = http.get(f"{url}/message/{log.provider_id}", auth=auth, timeout=TIMEOUT)
            if r.status_code >= 400:
                continue
            data = r.json()
        except (httpx.HTTPError, ValueError):
            break                                                   # the phone is away: next time
        rec = (data.get("recipients") or [{}])[0]
        state = rec.get("state") or data.get("state")
        if state == "Delivered":
            log.status = "delivered"
            changed += 1
        elif state in ANDROID_FAILED:
            log.status, log.error = "failed", (rec.get("error") or f"The phone says: {state}")[:300]
            changed += 1
    if changed:
        db.commit()
    return changed


# ─────────────────────────────────────────────────────────────── roadmap 24: an Indian SMS provider (DLT)
# In India a business SMS needs its company (PE ID), sender header and a template registered on DLT; the
# operator drops anything else. Only the one-time codes go by SMS this way (DLT_EVENTS); other messages
# go by WhatsApp. Two ways to send:
#   msg91    POST {MSG91_API_URL}/api/v5/flow, header authkey; body {template_id (MSG91's own template id,
#            mapped in its panel to the DLT template and header), recipients: [{mobiles: "91...", VAR1..}]};
#            success {"type": "success", "message": "<request id>"}
#   generic  any aggregator: an address (and body) with {to}, {to_plus}, {text}, {template_id}, {header},
#            {pe_id}, {key}, {unicode} filled in; success = HTTP 2xx (and, if set, a text in the answer)
# Delivery: the aggregator calls POST /api/messaging/sms-report/<secret> (MSG91: status "1" delivered,
# "2" / 16 / 17 / 20 / 25 failed).

DLT_EVENTS = ("login_code", "reset_code", "candidate_otp", "applicant_otp")
INDIA_FAILED = {"2", "16", "17", "20", "25"}


def dlt_vars(event: str, lang: str) -> list[str]:
    """The values of an SMS in the order they appear in its text (DLT's {#var#} order, MSG91's VAR1..)."""
    text = TEXTS.get(lang, TEXTS["en"]).get(event) or TEXTS["en"][event]
    return re.findall(r"\{(\w+)\}", text)


def dlt_text(event: str, lang: str) -> str:
    """The exact text to register on DLT, with {#var#} where the values go."""
    text = TEXTS.get(lang, TEXTS["en"]).get(event) or TEXTS["en"][event]
    return re.sub(r"\{\w+\}", "{#var#}", text)


def dlt_rows() -> list[dict]:
    """Every code SMS in every language: what to register on DLT (the Messaging page and its Excel)."""
    return [{"event": e, "language": lang, "label": EVENT_LABELS.get(e, e), "text": dlt_text(e, lang),
             "vars": dlt_vars(e, lang), "unicode": lang != "en"}
            for e in DLT_EVENTS for lang in LANGS if lang in TEXTS]


def india_ready(db: Session, cfg: dict | None = None) -> bool:
    i = (cfg or settings_of(db)).get("india") or {}
    if not has_secret(db, INDIA_KEY):
        return False
    return bool(i.get("mode") == "msg91" or (i.get("mode") == "generic" and (i.get("generic") or {}).get("url")))


def india_template(cfg: dict, event: str, lang: str) -> str | None:
    t = ((cfg.get("india") or {}).get("templates") or {})
    return (t.get(f"{event}:{lang}") or "").strip() or None


def _fill(s: str, values: dict, quote) -> str:
    for k, v in values.items():
        s = s.replace("{" + k + "}", quote(str(v)))
    return s


def _india_send(db: Session, cfg: dict, log: MessageLog, text: str, values: list[str], http) -> str:
    """Send one code SMS through the Indian aggregator; its request id. Raises with a plain reason."""
    from urllib.parse import quote as urlquote
    from app.core.config import settings as app_settings
    i = cfg.get("india") or {}
    key = _secret(db, INDIA_KEY)
    if not key:
        raise RuntimeError("The SMS provider's key is not set (Messaging page)")
    tid = india_template(cfg, log.event, log.language)
    if not tid:
        raise RuntimeError(f"No DLT template for {log.event} ({log.language}): add its template ID on the Messaging page")
    names = dlt_vars(log.event, log.language)
    by_name = dict(zip(EVENT_PARAMS.get(log.event, []), values))
    ordered = [by_name.get(n, "") for n in names]
    digits = re.sub(r"\D", "", log.to)
    try:
        if i.get("mode") == "msg91":
            rec = {"mobiles": digits, **{f"VAR{n + 1}": v for n, v in enumerate(ordered)}}
            r = http.post(f"{app_settings.MSG91_API_URL.rstrip('/')}/api/v5/flow",
                          headers={"authkey": key, "accept": "application/json"},
                          json={"template_id": tid, "short_url": "0", "recipients": [rec]}, timeout=TIMEOUT)
            data = r.json() if r.content else {}
            if r.status_code >= 400 or data.get("type") != "success":
                raise RuntimeError(f"MSG91 {r.status_code}: {data.get('message') or 'error'}")
            return str(data.get("message") or "")
        g = i.get("generic") or {}
        vals = {"to": digits, "to_plus": f"+{digits}", "text": text, "template_id": tid,
                "header": i.get("header") or "", "pe_id": i.get("pe_id") or "", "key": key,
                "unicode": "1" if log.language != "en" else "0"}
        url = _fill(g.get("url") or "", vals, lambda v: urlquote(v, safe=""))
        if (g.get("method") or "POST").upper() == "GET":
            r = http.get(url, timeout=TIMEOUT)
        elif (g.get("content_type") or "json") == "json":
            body = _fill(g.get("body") or "{}", vals, lambda v: json.dumps(v)[1:-1])
            r = http.post(url, content=body.encode(), headers={"content-type": "application/json"}, timeout=TIMEOUT)
        else:
            body = _fill(g.get("body") or "", vals, lambda v: urlquote(v, safe=""))
            r = http.post(url, content=body.encode(), headers={"content-type": "application/x-www-form-urlencoded"},
                          timeout=TIMEOUT)
        answer = r.text if hasattr(r, "text") else ""
        if r.status_code >= 400:
            raise RuntimeError(f"SMS provider {r.status_code}: {answer[:150]}")
        want = (g.get("success_text") or "").strip()
        if want and want not in answer:
            raise RuntimeError(f"SMS provider said: {answer[:150]}")
        m = re.search(r'"(?:message|id|request_id|requestId|msgid)"\s*:\s*"?([\w\-]+)', answer)
        return m.group(1) if m else ""
    except httpx.HTTPError as err:
        raise RuntimeError(f"The SMS provider didn't answer ({type(err).__name__})")


def india_report(db: Session, payload) -> int:
    """The aggregator's delivery report(s) (MSG91 sends one JSON object per number, possibly a list):
    the matching message (by its request id) becomes delivered / failed. The count changed."""
    items = payload if isinstance(payload, list) else [payload]
    changed = 0
    for p in items:
        if not isinstance(p, dict):
            continue
        rid = str(p.get("requestId") or p.get("request_id") or p.get("CRQID") or p.get("id") or "")
        status = str(p.get("status") if p.get("status") is not None else "")
        if not rid:
            continue
        log = (db.query(MessageLog).filter(MessageLog.provider == "india", MessageLog.provider_id == rid)
               .order_by(MessageLog.id.desc()).first())
        if log is None:
            continue
        if status == "1" or status.lower() == "delivered":
            log.status, changed = "delivered", changed + 1
        elif status in INDIA_FAILED or status.lower() in ("failed", "rejected"):
            log.status, log.error = "failed", (p.get("failureReason") or f"The operator says: {status}")[:300]
            changed += 1
    if changed:
        db.commit()
    return changed
