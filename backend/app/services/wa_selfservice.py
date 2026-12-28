"""
Roadmap 28 L: self-service on WhatsApp. A worker writes to the company's number; the reply is a menu and the
steps of what they picked, in their language (en / hi / ar), within WhatsApp's 24-hour service window (free
replies, no templates).

  handle(db, phone, text, option_id, message_id, provider) -> [reply]   one message in, the replies out
  verify_meta(raw, header, secret) / verify_twilio(url, form, header, token)   the webhook signatures
  parse_meta(payload) / send_meta(db, to, replies)                       Meta Cloud API
  twiml(replies, file_url)                                               Twilio (TwiML, numbered options)
  blank_old(db)                                                          what workers typed, blanked after N days

Who it is: the sender's number (WhatsApp checks it) matched to exactly one active employee, the same trust as
the WhatsApp sign-in code. A worker who writes always gets the replies; the opt-in (STOP / START) is for the
updates the company sends first. Leave, approvals and tickets go through the app's own functions and rules.
A reply: {"kind": "text" | "options" | "document", "text", "options": [(id, title, description)],
"button", "pdf", "filename"}.
"""
from __future__ import annotations

import base64
import contextvars
import hashlib
import hmac
import json
import re
import secrets
import threading
from calendar import month_abbr, month_name
from datetime import date, datetime, timedelta

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.langs import DIGITS, LETTERS, WORDS
from app.models.app_setting import AppSetting
from app.models.employee import Employee
from app.models.messaging import MessageLog, WaSession
from app.services import messaging, secretbox, wa_media

KEY, APP_SECRET = "wa_selfservice", "wa_selfservice_app_secret"
FEATURES = ("payslip", "balance", "apply", "myleaves", "attendance", "holidays", "claims", "help", "gatepass",
            "approvals", "files", "training")
NOT_IN_MENU = ("approvals", "files")
WHEN_DUE = ("training",)                                     # 34 J: in the menu only with courses to finish
DOC_KINDS = ("national_id", "passport", "visa", "residence_id", "work_permit", "labour_card", "driving_licence",
             "trade_certificate", "medical_fitness", "other")
DEFAULTS = {"enabled": False, "features": {f: True for f in FEATURES}, "keep_days": 90, "verify_token": "",
            "per_hour": 30}
STEP_MINUTES = 15
TEXT_STEPS = ("leave_dates", "leave_reason", "help_text", "reject_reason", "doc_number", "doc_expiry", "gate_times",
              "gate_reason")
TIMEOUT = httpx.Timeout(20.0, connect=5.0)

T = {
    "en": {
        "menu": "Hello {name}! What do you need?", "menu_button": "Menu",
        "test_only": "The test chat shows replies only; it does not approve, apply or change anything.",
        "test_no_pay": "The test chat does not show payslips.",
        "m:payslip": "Payslip", "m:balance": "Leave balance", "m:apply": "Apply for leave",
        "m:myleaves": "My leave requests", "m:attendance": "My attendance", "m:holidays": "Holidays",
        "m:claims": "Claims and advances", "m:help": "Talk to HR", "m:approvals": "Waiting for you", "m:gatepass": "Gate pass",
        "m:training": "My training", "d:training": "{n} course(s) to finish",
        "d:payslip": "The latest one, or write e.g. \"payslip October\"", "d:approvals": "{n} waiting for you",
        "unknown_number": "This number is not registered with us. Please contact HR.",
        "leaver": "Your employment has ended. Please contact HR.",
        "stopped": "Done: we won't send you WhatsApp updates. You can still write here; send START to turn them on.",
        "started": "Done: WhatsApp updates are on.",
        "not_understood": "Sorry, I didn't understand that.",
        "too_many": "Too many messages. Please try again in an hour.",
        "off": "This is not available on WhatsApp. Please use the app or contact HR.",
        "no_payslip": "No payslip yet. It comes once HR finalises the month.",
        "no_payslip_month": "No payslip for {month}.",
        "payslip": "Your payslip for {month}. Net pay: {net}.",
        "payslip_link": "Your payslip for {month}. Net pay: {net}. Open it in the app.",
        "balance": "Your leave balance ({year}):", "comp_off": "Comp-off",
        "lt": "Which leave?", "lt:casual": "Casual", "lt:sick": "Sick", "lt:earned": "Earned", "lt:comp_off": "Comp-off",
        "dates": "Which dates? e.g. \"12 Dec\", \"12-14 Dec\" or \"tomorrow\".",
        "bad_dates": "I couldn't read those dates. Try \"12 Dec\" or \"12-14 Dec\".",
        "ev:delivery": "Delivery date (expected or actual)? e.g. \"12 Jan\".",
        "ev:birth": "The child's birth date? e.g. \"12 Jan\".",
        "ev:adoption": "The adoption date? e.g. \"12 Jan\".",
        "ev:death": "The date of death? e.g. \"5 Dec\".",
        "ev:marriage": "The marriage date? e.g. \"12 Jan\".",
        "bad_event": "Please send one date, like \"12 Jan\".",
        "half": "Full day or half day?", "hd:full": "Full day", "hd:first": "First half", "hd:second": "Second half",
        "reason": "The reason (optional): write it, or tap Skip.", "rs:skip": "Skip",
        "confirm": "{kind} leave, {dates}{half}. Send the request?", "cf:yes": "Confirm", "cf:no": "Cancel",
        "sent": "Sent: your {kind} leave request ({dates}) is with your manager.",
        "sent_lop": "Sent: your {kind} leave request ({dates}) is with your manager. {lop:g} day(s) beyond your balance will be unpaid.",
        "cancelled": "Cancelled. Nothing was sent.", "error": "Not sent: {msg}",
        "no_leaves": "No leave requests yet.", "myleaves": "Your last leave requests:",
        "att_today": "Today: in {inn}, out {out}.", "att_none": "Today: no punch yet.",
        "att_month": "{month}: present {p} day(s), late {l}, half day {h}.",
        "no_holidays": "No holidays coming up.", "holidays": "Coming holidays:",
        "no_claims": "No claims or advances yet.", "claims": "Your claims and advances:",
        "help_ask": "Write your question for HR in one message.", "help_short": "Please write a little more.",
        "ticket": "Sent to HR: ticket #{id}. You'll get the reply here.",
        "no_approvals": "Nothing is waiting for you.", "approvals": "Waiting for your answer:",
        "ad": "{who}: {kind} leave, {dates}. {reason}", "ad:approve": "Approve", "ad:reject": "Reject",
        "reject_reason": "Why are you rejecting it? (one message)",
        "approved": "Approved: {who}'s leave ({dates}).", "rejected": "Rejected: {who}'s leave ({dates}).",
        "pending_hr": "Approved by you: {who}'s leave now waits for HR.",
        "status:pending": "waiting", "status:pending_hr": "waiting for HR", "status:approved": "approved",
        "status:rejected": "rejected",
        "file_what": "Got your {what}. What is it for?", "photo": "photo", "document": "document",
        "f:doc": "My ID / document", "f:bill": "Bill for a claim", "f:hr": "Send to HR", "f:cancel": "Cancel",
        "file_kind": "Please send a photo (JPG, PNG) or a PDF. Voice notes, videos and stickers can't be read here.",
        "file_big": "The file is over 10 MB. Please send a smaller photo or PDF.",
        "file_failed": "I couldn't get the file. Please send it again.",
        "file_off": "Files can't be received here. Please use the app or contact HR.",
        "file_note": "A file sent on WhatsApp.", "file_dropped": "OK, the file was not kept.",
        "doc_kind": "Which document is it?",
        "doc_number": "Its number (optional): write it, or tap Skip.", "dn:skip": "Skip",
        "doc_expiry": "Its expiry date, e.g. 15-03-2027.",
        "bad_date": "I couldn't read that date. Write it like 15-03-2027.",
        "doc_saved": "Saved: your {kind} is with HR to check. You'll see it under My documents.",
        "bill_pick": "Which expense is this bill for?",
        "no_bill_lines": "No expense in a draft claim needs a bill. Add the expense in the app first, then send the bill.",
        "bill_saved": "Attached: the bill for {line}.",
        "bl:new": "New bill: read it for me", "bd:new": "The AI reads it and makes a new expense",
        "bill_reading": "Reading the bill… I'll send you here what I read. It goes into your draft claim \"{claim}\".",
        "bill_read": "{what}: added to your draft claim \"{claim}\". Check it in the app before you send the claim.",
        "bill_unread": "I couldn't read the bill. It is in your draft claim \"{claim}\": fill in the amount and date in the app.",
        "hr_attached": "Sent to HR with ticket #{id}.",
        "help_file": "Write in one message what this is about, for HR.",
        "dk:national_id": "National ID", "dd:national_id": "Aadhaar, PAN, voter ID", "dk:passport": "Passport",
        "dk:visa": "Visa", "dk:residence_id": "Emirates ID / Iqama", "dk:work_permit": "Work permit",
        "dk:labour_card": "Labour card", "dk:driving_licence": "Driving licence",
        "dk:trade_certificate": "Trade certificate", "dd:trade_certificate": "ITI and others",
        "dk:medical_fitness": "Medical fitness", "dk:other": "Other",
        "gate_kind": "What is the gate pass for?", "gk:personal": "Personal work", "gk:official": "Company work",
        "gk:medical": "Medical",
        "gate_times": "Write when you go out and come back today, e.g. 14:00-16:00.",
        "bad_times": "I couldn't read the times. Write them like 14:00-16:00.",
        "gate_reason": "The reason in a few words (optional), or tap Skip.",
        "gate_sent": "Sent to your manager: {kind}, today {times}. You'll get the answer here.",
        "gate_over": " This is past your short-leave hours for the month, so HR will see it.",
        "gate_card": "{who}: gate pass ({kind}), {day} {times}. {reason}", "gd:approve": "Approve", "gd:reject": "Reject",
        "gate_ok": "Approved: {who}'s gate pass.", "gate_no": "Not approved: {who}'s gate pass.",
        "visitor_card": "Visitor at the gate for you: {who}. {purpose}", "vd:allow": "Allow", "vd:no": "Not now",
        "visitor_ok": "Done: the gate will let {who} in.", "visitor_no": "Done: the gate will tell {who} not now.",
        "gone": "This is already answered.",
        "first_half": " (first half)", "second_half": " (second half)", "reply_number": "Reply with a number:",
        "lt:short": "Short", "try_again": "please try again", "advance": "Advance",
        "month:1": "January", "month:2": "February", "month:3": "March", "month:4": "April",
        "month:5": "May", "month:6": "June", "month:7": "July", "month:8": "August",
        "month:9": "September", "month:10": "October", "month:11": "November", "month:12": "December",
    },
    "hi": {
        "test_only": "टेस्ट चैट सिर्फ़ जवाब दिखाता है; यह कुछ भी मंज़ूर, लागू या बदलता नहीं है।", "test_no_pay": "टेस्ट चैट पे-स्लिप नहीं दिखाता।",
        "menu": "नमस्ते {name}! आपको क्या चाहिए?", "menu_button": "मेनू",
        "m:payslip": "पे-स्लिप", "m:balance": "छुट्टी बैलेंस", "m:apply": "छुट्टी के लिए अर्ज़ी",
        "m:myleaves": "मेरी छुट्टी अर्ज़ियाँ", "m:attendance": "मेरी हाज़िरी", "m:holidays": "छुट्टियों की सूची",
        "m:claims": "क्लेम और एडवांस", "m:help": "HR से बात", "m:approvals": "आपकी मंज़ूरी के लिए", "m:gatepass": "गेट पास",
        "m:training": "मेरी ट्रेनिंग", "d:training": "{n} कोर्स पूरे करने हैं",
        "d:payslip": "सबसे नई, या लिखें \"payslip October\"", "d:approvals": "{n} आपके पास",
        "unknown_number": "यह नंबर हमारे पास दर्ज नहीं है। कृपया HR से संपर्क करें।",
        "leaver": "आपकी नौकरी समाप्त हो चुकी है। कृपया HR से संपर्क करें।",
        "stopped": "हो गया: अब हम आपको WhatsApp अपडेट नहीं भेजेंगे। आप यहाँ लिख सकते हैं; चालू करने के लिए START भेजें।",
        "started": "हो गया: WhatsApp अपडेट चालू हैं।",
        "not_understood": "माफ़ कीजिए, मैं समझ नहीं पाया।",
        "too_many": "बहुत ज़्यादा संदेश। कृपया एक घंटे बाद कोशिश करें।",
        "off": "यह WhatsApp पर उपलब्ध नहीं है। कृपया ऐप इस्तेमाल करें या HR से संपर्क करें।",
        "no_payslip": "अभी कोई पे-स्लिप नहीं है। HR महीना फ़ाइनल करेगा तब आएगी।",
        "no_payslip_month": "{month} की पे-स्लिप नहीं है।",
        "payslip": "{month} की आपकी पे-स्लिप। नेट वेतन: {net}।",
        "payslip_link": "{month} की आपकी पे-स्लिप। नेट वेतन: {net}। इसे ऐप में खोलें।",
        "balance": "आपका छुट्टी बैलेंस ({year}):", "comp_off": "कॉम्प-ऑफ़",
        "lt": "कौन सी छुट्टी?", "lt:casual": "कैज़ुअल", "lt:sick": "बीमारी", "lt:earned": "अर्जित", "lt:comp_off": "कॉम्प-ऑफ़",
        "dates": "कौन सी तारीख़? जैसे \"12 Dec\", \"12-14 Dec\" या \"कल\"।",
        "bad_dates": "तारीख़ समझ नहीं आई। \"12 Dec\" या \"12-14 Dec\" लिखें।",
        "ev:delivery": "डिलीवरी की तारीख़ (अनुमानित या असली)? जैसे \"12 Jan\"।",
        "ev:birth": "बच्चे के जन्म की तारीख़? जैसे \"12 Jan\"।",
        "ev:adoption": "गोद लेने की तारीख़? जैसे \"12 Jan\"।",
        "ev:death": "निधन की तारीख़? जैसे \"5 Dec\"।",
        "ev:marriage": "विवाह की तारीख़? जैसे \"12 Jan\"।",
        "bad_event": "एक तारीख़ भेजें, जैसे \"12 Jan\"।",
        "half": "पूरा दिन या आधा दिन?", "hd:full": "पूरा दिन", "hd:first": "पहला आधा", "hd:second": "दूसरा आधा",
        "reason": "कारण (ज़रूरी नहीं): लिखें, या छोड़ें दबाएँ।", "rs:skip": "छोड़ें",
        "confirm": "{kind} छुट्टी, {dates}{half}। अर्ज़ी भेजें?", "cf:yes": "भेजें", "cf:no": "रद्द करें",
        "sent": "भेज दी: आपकी {kind} छुट्टी की अर्ज़ी ({dates}) मैनेजर के पास है।",
        "sent_lop": "भेज दी: आपकी {kind} छुट्टी की अर्ज़ी ({dates}) मैनेजर के पास है। बैलेंस से ज़्यादा {lop:g} दिन बिना वेतन होंगे।",
        "cancelled": "रद्द। कुछ नहीं भेजा गया।", "error": "नहीं भेजी: {msg}",
        "no_leaves": "अभी कोई छुट्टी अर्ज़ी नहीं।", "myleaves": "आपकी पिछली छुट्टी अर्ज़ियाँ:",
        "att_today": "आज: आए {inn}, गए {out}।", "att_none": "आज: अभी कोई पंच नहीं।",
        "att_month": "{month}: हाज़िर {p} दिन, देर से {l}, आधा दिन {h}।",
        "no_holidays": "आगे कोई छुट्टी नहीं।", "holidays": "आने वाली छुट्टियाँ:",
        "no_claims": "अभी कोई क्लेम या एडवांस नहीं।", "claims": "आपके क्लेम और एडवांस:",
        "help_ask": "HR के लिए अपना सवाल एक संदेश में लिखें।", "help_short": "थोड़ा और लिखें।",
        "ticket": "HR को भेज दिया: टिकट #{id}। जवाब यहीं आएगा।",
        "no_approvals": "आपके पास कुछ बाकी नहीं।", "approvals": "आपके जवाब का इंतज़ार:",
        "ad": "{who}: {kind} छुट्टी, {dates}। {reason}", "ad:approve": "मंज़ूर", "ad:reject": "नामंज़ूर",
        "reject_reason": "नामंज़ूर करने का कारण? (एक संदेश)",
        "approved": "मंज़ूर: {who} की छुट्टी ({dates})।", "rejected": "नामंज़ूर: {who} की छुट्टी ({dates})।",
        "pending_hr": "आपने मंज़ूर की: {who} की छुट्टी अब HR के पास है।",
        "status:pending": "बाकी", "status:pending_hr": "HR के पास", "status:approved": "मंज़ूर",
        "status:rejected": "नामंज़ूर",
        "file_what": "आपकी {what} मिल गई। यह किसलिए है?", "photo": "फ़ोटो", "document": "फ़ाइल",
        "f:doc": "मेरा ID / दस्तावेज़", "f:bill": "क्लेम का बिल", "f:hr": "HR को भेजें", "f:cancel": "रद्द करें",
        "file_kind": "कृपया फ़ोटो (JPG, PNG) या PDF भेजें। वॉइस नोट, वीडियो और स्टिकर यहाँ नहीं पढ़े जाते।",
        "file_big": "फ़ाइल 10 MB से बड़ी है। छोटी फ़ोटो या PDF भेजें।",
        "file_failed": "फ़ाइल नहीं मिल पाई। कृपया दोबारा भेजें।",
        "file_off": "यहाँ फ़ाइल नहीं ली जाती। कृपया ऐप इस्तेमाल करें या HR से संपर्क करें।",
        "file_note": "WhatsApp पर भेजी गई फ़ाइल।", "file_dropped": "ठीक है, फ़ाइल नहीं रखी गई।",
        "doc_kind": "यह कौन सा दस्तावेज़ है?",
        "doc_number": "इसका नंबर (ज़रूरी नहीं): लिखें, या छोड़ें दबाएँ।", "dn:skip": "छोड़ें",
        "doc_expiry": "इसकी एक्सपायरी की तारीख़, जैसे 15-03-2027।",
        "bad_date": "तारीख़ समझ नहीं आई। ऐसे लिखें: 15-03-2027।",
        "doc_saved": "सेव हो गया: आपका {kind} HR के पास जाँच के लिए है। यह 'मेरे दस्तावेज़' में दिखेगा।",
        "bill_pick": "यह बिल किस खर्च का है?",
        "no_bill_lines": "किसी ड्राफ़्ट क्लेम में बिल बाकी नहीं है। पहले ऐप में खर्च जोड़ें, फिर बिल भेजें।",
        "bill_saved": "जुड़ गया: {line} का बिल।",
        "bl:new": "नया बिल: पढ़कर जोड़ें", "bd:new": "AI बिल पढ़कर नया खर्च बनाएगा",
        "bill_reading": "बिल पढ़ा जा रहा है… जो पढ़ा, वह यहीं भेजेंगे। यह आपके ड्राफ़्ट क्लेम \"{claim}\" में जुड़ेगा।",
        "bill_read": "{what}: आपके ड्राफ़्ट क्लेम \"{claim}\" में जुड़ गया। क्लेम भेजने से पहले ऐप में जाँच लें।",
        "bill_unread": "बिल पढ़ा नहीं जा सका। यह आपके ड्राफ़्ट क्लेम \"{claim}\" में है: ऐप में रकम और तारीख भर दें।",
        "hr_attached": "HR को भेज दिया, टिकट #{id} के साथ।",
        "help_file": "HR के लिए एक संदेश में लिखें कि यह किस बारे में है।",
        "dk:national_id": "पहचान पत्र", "dd:national_id": "आधार, PAN, वोटर ID", "dk:passport": "पासपोर्ट",
        "dk:visa": "वीज़ा", "dk:residence_id": "Emirates ID / इक़ामा", "dk:work_permit": "वर्क परमिट",
        "dk:labour_card": "लेबर कार्ड", "dk:driving_licence": "ड्राइविंग लाइसेंस",
        "dk:trade_certificate": "ट्रेड सर्टिफ़िकेट", "dd:trade_certificate": "ITI और अन्य",
        "dk:medical_fitness": "मेडिकल फ़िटनेस", "dk:other": "अन्य",
        "gate_kind": "गेट पास किस लिए है?", "gk:personal": "निजी काम", "gk:official": "कंपनी का काम",
        "gk:medical": "इलाज / दवा",
        "gate_times": "आज बाहर जाने और लौटने का समय लिखें, जैसे 14:00-16:00।",
        "bad_times": "समय समझ नहीं आया। ऐसे लिखें: 14:00-16:00।",
        "gate_reason": "कारण कुछ शब्दों में (ज़रूरी नहीं), या छोड़ें दबाएँ।",
        "gate_sent": "आपके मैनेजर को भेज दिया: {kind}, आज {times}। जवाब यहीं मिलेगा।",
        "gate_over": " यह इस महीने के छोटी छुट्टी के घंटों से ज़्यादा है, इसलिए HR इसे देखेगा।",
        "gate_card": "{who}: गेट पास ({kind}), {day} {times}। {reason}", "gd:approve": "मंज़ूर", "gd:reject": "नामंज़ूर",
        "gate_ok": "मंज़ूर: {who} का गेट पास।", "gate_no": "नामंज़ूर: {who} का गेट पास।",
        "visitor_card": "गेट पर आपसे मिलने: {who}। {purpose}", "vd:allow": "आने दें", "vd:no": "अभी नहीं",
        "visitor_ok": "हो गया: गेट {who} को अंदर आने देगा।", "visitor_no": "हो गया: गेट {who} को 'अभी नहीं' बताएगा।",
        "gone": "इसका जवाब पहले ही दिया जा चुका है।",
        "first_half": " (पहला आधा)", "second_half": " (दूसरा आधा)", "reply_number": "नंबर लिखकर जवाब दें:",
        "lt:short": "छोटी", "try_again": "कृपया फिर से कोशिश करें", "advance": "एडवांस",
        "month:1": "जनवरी", "month:2": "फ़रवरी", "month:3": "मार्च", "month:4": "अप्रैल",
        "month:5": "मई", "month:6": "जून", "month:7": "जुलाई", "month:8": "अगस्त",
        "month:9": "सितंबर", "month:10": "अक्टूबर", "month:11": "नवंबर", "month:12": "दिसंबर",
    },
    "ar": {
        "test_only": "محادثة الاختبار تعرض الردود فقط؛ لا توافق ولا تقدّم ولا تغيّر أي شيء.", "test_no_pay": "محادثة الاختبار لا تعرض قسائم الراتب.",
        "menu": "مرحبًا {name}! ماذا تحتاج؟", "menu_button": "القائمة",
        "m:payslip": "قسيمة الراتب", "m:balance": "رصيد الإجازات", "m:apply": "طلب إجازة",
        "m:myleaves": "طلبات إجازتي", "m:attendance": "حضوري", "m:holidays": "العطلات",
        "m:claims": "المطالبات والسلف", "m:help": "تواصل مع الموارد البشرية", "m:approvals": "بانتظار موافقتك", "m:gatepass": "تصريح خروج",
        "m:training": "تدريبي", "d:training": "{n} دورة لإكمالها",
        "d:payslip": "الأحدث، أو اكتب \"payslip October\"", "d:approvals": "{n} بانتظارك",
        "unknown_number": "هذا الرقم غير مسجل لدينا. يرجى التواصل مع الموارد البشرية.",
        "leaver": "انتهت خدمتك. يرجى التواصل مع الموارد البشرية.",
        "stopped": "تم: لن نرسل لك تحديثات واتساب. يمكنك الكتابة هنا؛ أرسل START لتشغيلها.",
        "started": "تم: تحديثات واتساب مفعّلة.",
        "not_understood": "عذرًا، لم أفهم ذلك.",
        "too_many": "رسائل كثيرة جدًا. يرجى المحاولة بعد ساعة.",
        "off": "هذا غير متاح على واتساب. يرجى استخدام التطبيق أو التواصل مع الموارد البشرية.",
        "no_payslip": "لا توجد قسيمة راتب بعد. تصدر عندما تعتمد الموارد البشرية الشهر.",
        "no_payslip_month": "لا توجد قسيمة راتب لشهر {month}.",
        "payslip": "قسيمة راتبك لشهر {month}. صافي الراتب: {net}.",
        "payslip_link": "قسيمة راتبك لشهر {month}. صافي الراتب: {net}. افتحها في التطبيق.",
        "balance": "رصيد إجازاتك ({year}):", "comp_off": "إجازة تعويضية",
        "lt": "أي إجازة؟", "lt:casual": "عارضة", "lt:sick": "مرضية", "lt:earned": "سنوية", "lt:comp_off": "تعويضية",
        "dates": "ما التواريخ؟ مثل \"12 Dec\" أو \"12-14 Dec\" أو \"غدًا\".",
        "bad_dates": "لم أستطع قراءة التواريخ. جرّب \"12 Dec\" أو \"12-14 Dec\".",
        "ev:delivery": "تاريخ الولادة (المتوقع أو الفعلي)؟ مثل \"12 Jan\".",
        "ev:birth": "تاريخ ميلاد الطفل؟ مثل \"12 Jan\".",
        "ev:adoption": "تاريخ التبني؟ مثل \"12 Jan\".",
        "ev:death": "تاريخ الوفاة؟ مثل \"5 Dec\".",
        "ev:marriage": "تاريخ الزواج؟ مثل \"12 Jan\".",
        "bad_event": "أرسل تاريخًا واحدًا، مثل \"12 Jan\".",
        "half": "يوم كامل أم نصف يوم؟", "hd:full": "يوم كامل", "hd:first": "النصف الأول", "hd:second": "النصف الثاني",
        "reason": "السبب (اختياري): اكتبه أو اضغط تخطي.", "rs:skip": "تخطي",
        "confirm": "إجازة {kind}، {dates}{half}. إرسال الطلب؟", "cf:yes": "تأكيد", "cf:no": "إلغاء",
        "sent": "تم الإرسال: طلبك لإجازة {kind} ({dates}) لدى مديرك.",
        "sent_lop": "تم الإرسال: طلبك لإجازة {kind} ({dates}) لدى مديرك. الأيام الزائدة عن رصيدك ({lop:g}) ستكون بدون أجر.",
        "cancelled": "أُلغي. لم يُرسل شيء.", "error": "لم يُرسل: {msg}",
        "no_leaves": "لا توجد طلبات إجازة بعد.", "myleaves": "آخر طلبات إجازتك:",
        "att_today": "اليوم: دخول {inn}، خروج {out}.", "att_none": "اليوم: لا توجد بصمة بعد.",
        "att_month": "{month}: حضور {p} يوم، تأخير {l}، نصف يوم {h}.",
        "no_holidays": "لا توجد عطلات قادمة.", "holidays": "العطلات القادمة:",
        "no_claims": "لا توجد مطالبات أو سلف بعد.", "claims": "مطالباتك وسلفك:",
        "help_ask": "اكتب سؤالك للموارد البشرية في رسالة واحدة.", "help_short": "يرجى كتابة المزيد قليلًا.",
        "ticket": "أُرسل إلى الموارد البشرية: تذكرة #{id}. سيصلك الرد هنا.",
        "no_approvals": "لا شيء بانتظارك.", "approvals": "بانتظار ردك:",
        "ad": "طلب من {who}: إجازة {kind}، {dates}. {reason}", "ad:approve": "موافقة", "ad:reject": "رفض",
        "reject_reason": "لماذا ترفضها؟ (رسالة واحدة)",
        "approved": "تمت الموافقة: إجازة {who} ({dates}).", "rejected": "رُفضت: إجازة {who} ({dates}).",
        "pending_hr": "وافقت عليها: إجازة {who} بانتظار الموارد البشرية الآن.",
        "status:pending": "قيد الانتظار", "status:pending_hr": "لدى الموارد البشرية", "status:approved": "موافق عليها",
        "status:rejected": "مرفوضة",
        "file_what": "استلمت {what}. لأي غرض؟", "photo": "الصورة", "document": "الملف",
        "f:doc": "هويتي / مستند", "f:bill": "فاتورة لمطالبة", "f:hr": "إلى الموارد البشرية", "f:cancel": "إلغاء",
        "file_kind": "يرجى إرسال صورة (JPG أو PNG) أو ملف PDF. لا يمكن قراءة الرسائل الصوتية والفيديو والملصقات هنا.",
        "file_big": "الملف أكبر من 10 ميغابايت. أرسل صورة أو PDF أصغر.",
        "file_failed": "لم أستطع استلام الملف. يرجى إرساله مرة أخرى.",
        "file_off": "لا يمكن استلام الملفات هنا. يرجى استخدام التطبيق أو التواصل مع الموارد البشرية.",
        "file_note": "ملف أُرسل عبر واتساب.", "file_dropped": "حسنًا، لم يُحفظ الملف.",
        "doc_kind": "ما نوع هذا المستند؟",
        "doc_number": "رقمه (اختياري): اكتبه أو اضغط تخطي.", "dn:skip": "تخطي",
        "doc_expiry": "تاريخ انتهائه، مثل 15-03-2027.",
        "bad_date": "لم أستطع قراءة التاريخ. اكتبه هكذا: 15-03-2027.",
        "doc_saved": "تم الحفظ: {kind} لدى الموارد البشرية للتحقق. ستجده في مستنداتي.",
        "bill_pick": "لأي مصروف هذه الفاتورة؟",
        "no_bill_lines": "لا يوجد مصروف في مطالبة مسودة يحتاج فاتورة. أضف المصروف في التطبيق أولاً ثم أرسل الفاتورة.",
        "bill_saved": "أُرفقت فاتورة {line}.",
        "bl:new": "فاتورة جديدة: اقرأها لي", "bd:new": "يقرؤها الذكاء الاصطناعي وينشئ مصروفًا جديدًا",
        "bill_reading": "جارٍ قراءة الفاتورة… سأرسل لك هنا ما قرأته. ستُضاف إلى مطالبتك المسودة \"{claim}\".",
        "bill_read": "{what}: أُضيفت إلى مطالبتك المسودة \"{claim}\". راجعها في التطبيق قبل إرسال المطالبة.",
        "bill_unread": "تعذرت قراءة الفاتورة. هي في مطالبتك المسودة \"{claim}\": أدخل المبلغ والتاريخ في التطبيق.",
        "hr_attached": "أُرسل إلى الموارد البشرية مع التذكرة #{id}.",
        "help_file": "اكتب في رسالة واحدة للموارد البشرية عمّ يتعلق هذا.",
        "dk:national_id": "الهوية الوطنية", "dd:national_id": "Aadhaar / PAN", "dk:passport": "جواز السفر",
        "dk:visa": "التأشيرة", "dk:residence_id": "الهوية / الإقامة", "dd:residence_id": "Emirates ID / Iqama",
        "dk:work_permit": "تصريح العمل", "dk:labour_card": "بطاقة العمل", "dk:driving_licence": "رخصة القيادة",
        "dk:trade_certificate": "شهادة مهنية", "dd:trade_certificate": "ITI وغيرها", "dk:medical_fitness": "اللياقة الطبية", "dk:other": "أخرى",
        "gate_kind": "لأي غرض تصريح الخروج؟", "gk:personal": "عمل شخصي", "gk:official": "عمل للشركة",
        "gk:medical": "علاج",
        "gate_times": "اكتب وقت الخروج والعودة اليوم، مثل 14:00-16:00.",
        "bad_times": "لم أفهم الوقت. اكتبه هكذا: 14:00-16:00.",
        "gate_reason": "السبب في كلمات قليلة (اختياري)، أو اضغط تخطي.",
        "gate_sent": "أُرسل إلى مديرك: {kind}، اليوم {times}. سيصلك الرد هنا.",
        "gate_over": " هذا يتجاوز ساعات الإذن القصير لهذا الشهر، لذا ستراه الموارد البشرية.",
        "gate_card": "طلب من {who}: تصريح خروج ({kind})، {day} {times}. {reason}", "gd:approve": "موافقة", "gd:reject": "رفض",
        "gate_ok": "تمت الموافقة: تصريح خروج {who}.", "gate_no": "لم تتم الموافقة: تصريح خروج {who}.",
        "visitor_card": "زائر يريد مقابلتك عند البوابة: {who}. {purpose}", "vd:allow": "اسمح", "vd:no": "ليس الآن",
        "visitor_ok": "تم: ستسمح البوابة بدخول {who}.", "visitor_no": "تم: ستخبر البوابة {who} بأن الوقت غير مناسب.",
        "gone": "تمت الإجابة على هذا من قبل.",
        "first_half": " (النصف الأول)", "second_half": " (النصف الثاني)", "reply_number": "رد برقم:",
        "lt:short": "قصيرة", "try_again": "يرجى المحاولة مرة أخرى", "advance": "سلفة",
        "month:1": "يناير", "month:2": "فبراير", "month:3": "مارس", "month:4": "أبريل",
        "month:5": "مايو", "month:6": "يونيو", "month:7": "يوليو", "month:8": "أغسطس",
        "month:9": "سبتمبر", "month:10": "أكتوبر", "month:11": "نوفمبر", "month:12": "ديسمبر",
    },
    "mr": {
        "test_only": "टेस्ट चॅट फक्त उत्तरे दाखवते; ते काहीही मंजूर, अर्ज किंवा बदल करत नाही.", "test_no_pay": "टेस्ट चॅट पेस्लिप दाखवत नाही.",
        "menu": "नमस्कार {name}! तुम्हाला काय हवे आहे?",
        "menu_button": "मेनू",
        "m:payslip": "पेस्लिप",
        "m:balance": "शिल्लक रजा",
        "m:apply": "रजेचा अर्ज करा",
        "m:myleaves": "माझे रजेचे अर्ज",
        "m:attendance": "माझी हजेरी",
        "m:holidays": "सुट्ट्यांची यादी",
        "m:claims": "क्लेम आणि ॲडव्हान्स",
        "m:help": "HR शी बोला",
        "m:approvals": "तुमच्या मंजुरीसाठी",
        "m:gatepass": "गेट पास",
        "m:training": "माझी ट्रेनिंग",
        "d:training": "{n} कोर्स पूर्ण करायचे आहेत",
        "d:payslip": "सर्वात नवीन, किंवा लिहा उदा. \"payslip October\"",
        "d:approvals": "{n} तुमच्याकडे बाकी",
        "unknown_number": "हा नंबर आमच्याकडे नोंदलेला नाही. कृपया HR शी संपर्क करा.",
        "leaver": "तुमची नोकरी संपली आहे. कृपया HR शी संपर्क करा.",
        "stopped": ("झाले: आता आम्ही तुम्हाला WhatsApp अपडेट पाठवणार नाही. तुम्ही इथे लिहू शकता; ते पुन्हा चालू "
                    "करण्यासाठी START पाठवा."),
        "started": "झाले: WhatsApp अपडेट चालू आहेत.",
        "not_understood": "माफ करा, मला ते समजले नाही.",
        "too_many": "खूप जास्त मेसेज. कृपया एका तासाने पुन्हा प्रयत्न करा.",
        "off": "हे WhatsApp वर उपलब्ध नाही. कृपया ॲप वापरा किंवा HR शी संपर्क करा.",
        "no_payslip": "अजून पेस्लिप नाही. HR महिना फायनल करेल तेव्हा ती येईल.",
        "no_payslip_month": "{month} ची पेस्लिप नाही.",
        "payslip": "तुमची {month} ची पेस्लिप. हातात येणारा पगार: {net}.",
        "payslip_link": "तुमची {month} ची पेस्लिप. हातात येणारा पगार: {net}. ती ॲपमध्ये उघडा.",
        "balance": "तुमची शिल्लक रजा ({year}):",
        "comp_off": "कॉम्प-ऑफ",
        "lt": "कोणती रजा?",
        "lt:casual": "किरकोळ",
        "lt:sick": "आजारपण",
        "lt:earned": "अर्जित",
        "lt:comp_off": "कॉम्प-ऑफ",
        "dates": "कोणत्या तारखा? उदा. \"12 Dec\", \"12-14 Dec\" किंवा \"tomorrow\".",
        "bad_dates": "त्या तारखा मला वाचता आल्या नाहीत. \"12 Dec\" किंवा \"12-14 Dec\" असे लिहून पाहा.",
        "ev:delivery": "प्रसूतीची तारीख (अपेक्षित किंवा प्रत्यक्ष)? उदा. \"12 Jan\".",
        "ev:birth": "बाळाच्या जन्माची तारीख? उदा. \"12 Jan\".",
        "ev:adoption": "दत्तक घेतल्याची तारीख? उदा. \"12 Jan\".",
        "ev:death": "निधनाची तारीख? उदा. \"5 Dec\".",
        "ev:marriage": "लग्नाची तारीख? उदा. \"12 Jan\".",
        "bad_event": "एकच तारीख पाठवा, उदा. \"12 Jan\".",
        "half": "पूर्ण दिवस की अर्धा दिवस?",
        "hd:full": "पूर्ण दिवस",
        "hd:first": "पहिला अर्धा",
        "hd:second": "दुसरा अर्धा",
        "reason": "कारण (गरजेचे नाही): ते लिहा, किंवा \"वगळा\" दाबा.",
        "rs:skip": "वगळा",
        "confirm": "{kind} रजा, {dates}{half}. विनंती पाठवायची?",
        "cf:yes": "पाठवा",
        "cf:no": "रद्द करा",
        "sent": "पाठवली: तुमची {kind} रजेची विनंती ({dates}) तुमच्या मॅनेजरकडे आहे.",
        "sent_lop": ("पाठवली: तुमची {kind} रजेची विनंती ({dates}) तुमच्या मॅनेजरकडे आहे. शिल्लक रजेपेक्षा जास्त "
                     "{lop:g} दिवस बिनपगारी असतील."),
        "cancelled": "रद्द केले. काहीही पाठवले नाही.",
        "error": "पाठवली नाही: {msg}",
        "no_leaves": "अजून कोणताही रजेचा अर्ज नाही.",
        "myleaves": "तुमचे मागचे रजेचे अर्ज:",
        "att_today": "आज: आलात {inn}, गेलात {out}.",
        "att_none": "आज: अजून कोणताही पंच नाही.",
        "att_month": "{month}: हजर {p} दिवस, उशीर {l}, अर्धा दिवस {h}.",
        "no_holidays": "पुढे कोणतीही सुट्टी नाही.",
        "holidays": "येणाऱ्या सुट्ट्या:",
        "no_claims": "अजून कोणतेही क्लेम किंवा ॲडव्हान्स नाहीत.",
        "claims": "तुमचे क्लेम आणि ॲडव्हान्स:",
        "help_ask": "HR साठी तुमचा प्रश्न एकाच मेसेजमध्ये लिहा.",
        "help_short": "कृपया थोडे अजून लिहा.",
        "ticket": "HR ला पाठवले: तिकीट #{id}. उत्तर तुम्हाला इथेच मिळेल.",
        "no_approvals": "तुमच्याकडे काहीही बाकी नाही.",
        "approvals": "तुमच्या उत्तराची वाट पाहत आहेत:",
        "ad": "{who}: {kind} रजा, {dates}. {reason}",
        "ad:approve": "मंजूर करा",
        "ad:reject": "नामंजूर करा",
        "reject_reason": "तुम्ही नामंजूर का करत आहात? (एक मेसेज)",
        "approved": "मंजूर: {who} यांची रजा ({dates}).",
        "rejected": "नामंजूर: {who} यांची रजा ({dates}).",
        "pending_hr": "तुम्ही मंजूर केली: {who} यांची रजा आता HR कडे वाट पाहत आहे.",
        "status:pending": "बाकी",
        "status:pending_hr": "HR कडे",
        "status:approved": "मंजूर",
        "status:rejected": "नामंजूर",
        "file_what": "तुमचा {what} मिळाला. तो कशासाठी आहे?",
        "photo": "फोटो",
        "document": "फाइल",
        "f:doc": "माझे ID / कागदपत्र",
        "f:bill": "क्लेमचे बिल",
        "f:hr": "HR ला पाठवा",
        "f:cancel": "रद्द करा",
        "file_kind": "कृपया फोटो (JPG, PNG) किंवा PDF पाठवा. व्हॉइस नोट, व्हिडिओ आणि स्टिकर इथे वाचता येत नाहीत.",
        "file_big": "फाइल 10 MB पेक्षा मोठी आहे. कृपया लहान फोटो किंवा PDF पाठवा.",
        "file_failed": "मला फाइल मिळाली नाही. कृपया ती पुन्हा पाठवा.",
        "file_off": "इथे फाइल घेता येत नाहीत. कृपया ॲप वापरा किंवा HR शी संपर्क करा.",
        "file_note": "WhatsApp वर पाठवलेली फाइल.",
        "file_dropped": "ठीक आहे, फाइल ठेवली नाही.",
        "doc_kind": "हे कोणते कागदपत्र आहे?",
        "doc_number": "त्याचा नंबर (गरजेचे नाही): तो लिहा, किंवा \"वगळा\" दाबा.",
        "dn:skip": "वगळा",
        "doc_expiry": "त्याची मुदत संपण्याची तारीख, उदा. 15-03-2027.",
        "bad_date": "ती तारीख मला वाचता आली नाही. 15-03-2027 अशी लिहा.",
        "doc_saved": "सेव्ह झाले: तुमचे {kind} HR कडे तपासणीसाठी आहे. ते तुम्हाला \"माझी कागदपत्रे\" मध्ये दिसेल.",
        "bill_pick": "हे बिल कोणत्या खर्चाचे आहे?",
        "no_bill_lines": "ड्राफ्ट क्लेममधील कोणत्याही खर्चाला बिलाची गरज नाही. आधी ॲपमध्ये खर्च जोडा, मग बिल पाठवा.",
        "bill_saved": "जोडले: {line} चे बिल.",
        "bl:new": "नवीन बिल: वाचून जोडा",
        "bd:new": "AI बिल वाचून नवीन खर्च तयार करेल",
        "bill_reading": "बिल वाचत आहे… मी काय वाचले ते इथे पाठवेन. ते तुमच्या ड्राफ्ट क्लेम \"{claim}\" मध्ये जाईल.",
        "bill_read": "{what}: तुमच्या ड्राफ्ट क्लेम \"{claim}\" मध्ये जोडले. क्लेम पाठवण्याआधी ॲपमध्ये तपासा.",
        "bill_unread": ("मला बिल वाचता आले नाही. ते तुमच्या ड्राफ्ट क्लेम \"{claim}\" मध्ये आहे: ॲपमध्ये रक्कम "
                        "आणि तारीख भरा."),
        "hr_attached": "HR ला पाठवले, तिकीट #{id} सोबत.",
        "help_file": "हे कशाबद्दल आहे ते HR साठी एकाच मेसेजमध्ये लिहा.",
        "dk:national_id": "ओळखपत्र",
        "dd:national_id": "Aadhaar, PAN, मतदार ओळखपत्र",
        "dk:passport": "पासपोर्ट",
        "dk:visa": "व्हिसा",
        "dk:residence_id": "Emirates ID/Iqama कार्ड",
        "dk:work_permit": "वर्क परमिट",
        "dk:labour_card": "लेबर कार्ड",
        "dk:driving_licence": "ड्रायव्हिंग लायसन्स",
        "dk:trade_certificate": "ट्रेड सर्टिफिकेट",
        "dd:trade_certificate": "ITI आणि इतर",
        "dk:medical_fitness": "मेडिकल फिटनेस",
        "dk:other": "इतर",
        "gate_kind": "गेट पास कशासाठी आहे?",
        "gk:personal": "खासगी काम",
        "gk:official": "कंपनीचे काम",
        "gk:medical": "उपचार / औषध",
        "gate_times": "आज तुम्ही कधी बाहेर जाणार आणि परत येणार ते लिहा, उदा. 14:00-16:00.",
        "bad_times": "त्या वेळा मला वाचता आल्या नाहीत. 14:00-16:00 अशा लिहा.",
        "gate_reason": "कारण काही शब्दांत (गरजेचे नाही), किंवा \"वगळा\" दाबा.",
        "gate_sent": "तुमच्या मॅनेजरला पाठवले: {kind}, आज {times}. उत्तर तुम्हाला इथेच मिळेल.",
        "gate_over": " हे या महिन्याच्या तुमच्या शॉर्ट लीव्हच्या तासांपेक्षा जास्त आहे, म्हणून HR हे पाहील.",
        "gate_card": "{who}: गेट पास ({kind}), {day} {times}. {reason}",
        "gd:approve": "मंजूर करा",
        "gd:reject": "नामंजूर करा",
        "gate_ok": "मंजूर: {who} यांचा गेट पास.",
        "gate_no": "मंजूर नाही: {who} यांचा गेट पास.",
        "visitor_card": "तुम्हाला भेटायला गेटवर पाहुणे: {who}. {purpose}",
        "vd:allow": "येऊ द्या",
        "vd:no": "आत्ता नको",
        "visitor_ok": "झाले: गेटवर {who} यांना आत सोडले जाईल.",
        "visitor_no": "झाले: गेटवर {who} यांना 'आत्ता नको' असे सांगितले जाईल.",
        "gone": "याचे उत्तर आधीच दिले आहे.",
        "first_half": " (पहिला अर्धा)",
        "second_half": " (दुसरा अर्धा)",
        "reply_number": "नंबर लिहून उत्तर द्या:",
        "lt:short": "अल्प",
        "try_again": "कृपया पुन्हा प्रयत्न करा",
        "advance": "ॲडव्हान्स",
        "month:1": "जानेवारी",
        "month:2": "फेब्रुवारी",
        "month:3": "मार्च",
        "month:4": "एप्रिल",
        "month:5": "मे",
        "month:6": "जून",
        "month:7": "जुलै",
        "month:8": "ऑगस्ट",
        "month:9": "सप्टेंबर",
        "month:10": "ऑक्टोबर",
        "month:11": "नोव्हेंबर",
        "month:12": "डिसेंबर",
    },
    "ta": {
        "test_only": "சோதனை அரட்டை பதில்களை மட்டுமே காட்டும்; எதையும் அனுமதிக்கவோ, விண்ணப்பிக்கவோ, மாற்றவோ செய்யாது.", "test_no_pay": "சோதனை அரட்டை பேஸ்லிப்பைக் காட்டாது.",
        "menu": "வணக்கம் {name}! உங்களுக்கு என்ன வேண்டும்?",
        "menu_button": "மெனு",
        "m:payslip": "பேஸ்லிப்",
        "m:balance": "விடுப்பு இருப்பு",
        "m:apply": "விடுப்பு கேள்",
        "m:myleaves": "என் விடுப்புகள்",
        "m:attendance": "என் வருகை",
        "m:holidays": "விடுமுறை நாட்கள்",
        "m:claims": "கோரிக்கை, முன்பணம்",
        "m:help": "HR-இடம் பேசு",
        "m:approvals": "உங்கள் முடிவுக்கு",
        "m:gatepass": "கேட் பாஸ்",
        "m:training": "என் பயிற்சி",
        "d:training": "முடிக்க வேண்டிய பாடங்கள்: {n}",
        "d:payslip": "சமீபத்தியது, அல்லது எழுதவும் உதா. \"payslip October\"",
        "d:approvals": "{n} உங்களுக்காகக் காத்திருக்கின்றன",
        "unknown_number": "இந்த எண் எங்களிடம் பதிவு செய்யப்படவில்லை. HR-ஐத் தொடர்பு கொள்ளவும்.",
        "leaver": "உங்கள் வேலை முடிந்துவிட்டது. HR-ஐத் தொடர்பு கொள்ளவும்.",
        "stopped": ("முடிந்தது: இனி WhatsApp தகவல்கள் அனுப்ப மாட்டோம். இங்கே எழுதலாம்; மீண்டும் இயக்க START "
                    "அனுப்பவும்."),
        "started": "முடிந்தது: WhatsApp தகவல்கள் இயக்கத்தில் உள்ளன.",
        "not_understood": "மன்னிக்கவும், எனக்குப் புரியவில்லை.",
        "too_many": "அதிகமான செய்திகள். ஒரு மணி நேரம் கழித்து மீண்டும் முயலவும்.",
        "off": "இது WhatsApp-இல் கிடைக்காது. ஆப்பைப் பயன்படுத்தவும் அல்லது HR-ஐத் தொடர்பு கொள்ளவும்.",
        "no_payslip": "இன்னும் பேஸ்லிப் இல்லை. HR மாதத்தை இறுதி செய்ததும் வரும்.",
        "no_payslip_month": "{month}-க்கு பேஸ்லிப் இல்லை.",
        "payslip": "{month} மாத உங்கள் பேஸ்லிப். நிகரச் சம்பளம்: {net}.",
        "payslip_link": "{month} மாத உங்கள் பேஸ்லிப். நிகரச் சம்பளம்: {net}. ஆப்பில் திறக்கவும்.",
        "balance": "உங்கள் விடுப்பு இருப்பு ({year}):",
        "comp_off": "மாற்று விடுப்பு",
        "lt": "எந்த விடுப்பு?",
        "lt:casual": "சாதாரண",
        "lt:sick": "மருத்துவ",
        "lt:earned": "ஈட்டிய",
        "lt:comp_off": "மாற்று விடுப்பு",
        "dates": "எந்தத் தேதிகள்? உதா. \"12 Dec\", \"12-14 Dec\" அல்லது \"tomorrow\".",
        "bad_dates": "அந்தத் தேதிகளைப் படிக்க முடியவில்லை. \"12 Dec\" அல்லது \"12-14 Dec\" என முயலவும்.",
        "ev:delivery": "பிரசவ தேதி (எதிர்பார்க்கப்படும் அல்லது உண்மையான)? உதா. \"12 Jan\".",
        "ev:birth": "குழந்தை பிறந்த தேதி? உதா. \"12 Jan\".",
        "ev:adoption": "தத்தெடுத்த தேதி? உதா. \"12 Jan\".",
        "ev:death": "இறப்பு தேதி? உதா. \"5 Dec\".",
        "ev:marriage": "திருமண தேதி? உதா. \"12 Jan\".",
        "bad_event": "ஒரு தேதியை அனுப்பவும், உதா. \"12 Jan\".",
        "half": "முழு நாளா அரை நாளா?",
        "hd:full": "முழு நாள்",
        "hd:first": "முதல் பாதி",
        "hd:second": "இரண்டாம் பாதி",
        "reason": "காரணம் (விருப்பம்): எழுதவும், அல்லது தவிர் தட்டவும்.",
        "rs:skip": "தவிர்",
        "confirm": "{kind} விடுப்பு, {dates}{half}. கோரிக்கையை அனுப்பவா?",
        "cf:yes": "உறுதிசெய்",
        "cf:no": "ரத்து செய்",
        "sent": "அனுப்பப்பட்டது: உங்கள் {kind} விடுப்புக் கோரிக்கை ({dates}) உங்கள் மேனேஜரிடம் உள்ளது.",
        "sent_lop": ("அனுப்பப்பட்டது: உங்கள் {kind} விடுப்புக் கோரிக்கை ({dates}) உங்கள் மேனேஜரிடம் உள்ளது. "
                     "உங்கள் இருப்புக்கு மேல் உள்ள {lop:g} நாள் சம்பளம் இல்லாதது."),
        "cancelled": "ரத்து செய்யப்பட்டது. எதுவும் அனுப்பப்படவில்லை.",
        "error": "அனுப்பப்படவில்லை: {msg}",
        "no_leaves": "இன்னும் விடுப்புக் கோரிக்கைகள் இல்லை.",
        "myleaves": "உங்கள் கடைசி விடுப்புக் கோரிக்கைகள்:",
        "att_today": "இன்று: வருகை {inn}, வெளியேற்றம் {out}.",
        "att_none": "இன்று: இன்னும் பஞ்ச் இல்லை.",
        "att_month": "{month}: வந்தது {p} நாள், தாமதம் {l}, அரை நாள் {h}.",
        "no_holidays": "வரவிருக்கும் விடுமுறைகள் இல்லை.",
        "holidays": "வரவிருக்கும் விடுமுறைகள்:",
        "no_claims": "இன்னும் கோரிக்கைகளோ முன்பணங்களோ இல்லை.",
        "claims": "உங்கள் கோரிக்கைகள், முன்பணங்கள்:",
        "help_ask": "HR-க்கான உங்கள் கேள்வியை ஒரே செய்தியில் எழுதவும்.",
        "help_short": "இன்னும் கொஞ்சம் எழுதவும்.",
        "ticket": "HR-க்கு அனுப்பப்பட்டது: டிக்கெட் #{id}. பதில் இங்கே வரும்.",
        "no_approvals": "உங்களுக்காக எதுவும் காத்திருக்கவில்லை.",
        "approvals": "உங்கள் பதிலுக்காகக் காத்திருப்பவை:",
        "ad": "{who}: {kind} விடுப்பு, {dates}. {reason}",
        "ad:approve": "அனுமதி",
        "ad:reject": "நிராகரி",
        "reject_reason": "ஏன் நிராகரிக்கிறீர்கள்? (ஒரே செய்தியில்)",
        "approved": "அனுமதிக்கப்பட்டது: {who}-இன் விடுப்பு ({dates}).",
        "rejected": "நிராகரிக்கப்பட்டது: {who}-இன் விடுப்பு ({dates}).",
        "pending_hr": "நீங்கள் அனுமதித்தீர்கள்: {who}-இன் விடுப்பு இப்போது HR-க்காகக் காத்திருக்கிறது.",
        "status:pending": "காத்திருக்கிறது",
        "status:pending_hr": "HR-க்காகக் காத்திருக்கிறது",
        "status:approved": "அனுமதிக்கப்பட்டது",
        "status:rejected": "நிராகரிக்கப்பட்டது",
        "file_what": "உங்கள் {what} கிடைத்தது. இது எதற்காக?",
        "photo": "புகைப்படம்",
        "document": "ஆவணம்",
        "f:doc": "என் ID / ஆவணம்",
        "f:bill": "செலவுக்கான பில்",
        "f:hr": "HR-க்கு அனுப்பு",
        "f:cancel": "ரத்து செய்",
        "file_kind": ("புகைப்படம் (JPG, PNG) அல்லது PDF அனுப்பவும். குரல் செய்திகள், வீடியோக்கள், ஸ்டிக்கர்களை "
                      "இங்கே படிக்க முடியாது."),
        "file_big": "கோப்பு 10 MB-க்கு மேல் உள்ளது. சிறிய புகைப்படம் அல்லது PDF அனுப்பவும்.",
        "file_failed": "கோப்பைப் பெற முடியவில்லை. மீண்டும் அனுப்பவும்.",
        "file_off": "இங்கே கோப்புகளைப் பெற முடியாது. ஆப்பைப் பயன்படுத்தவும் அல்லது HR-ஐத் தொடர்பு கொள்ளவும்.",
        "file_note": "WhatsApp-இல் அனுப்பிய கோப்பு.",
        "file_dropped": "சரி, கோப்பு வைக்கப்படவில்லை.",
        "doc_kind": "இது எந்த ஆவணம்?",
        "doc_number": "அதன் எண் (விருப்பம்): எழுதவும், அல்லது தவிர் தட்டவும்.",
        "dn:skip": "தவிர்",
        "doc_expiry": "அதன் காலாவதி தேதி, உதா. 15-03-2027.",
        "bad_date": "அந்தத் தேதியைப் படிக்க முடியவில்லை. 15-03-2027 போல எழுதவும்.",
        "doc_saved": "சேமிக்கப்பட்டது: உங்கள் {kind} சரிபார்க்க HR-இடம் உள்ளது. என் ஆவணங்களில் பார்க்கலாம்.",
        "bill_pick": "இந்த பில் எந்தச் செலவுக்கானது?",
        "no_bill_lines": ("வரைவுக் கோரிக்கையில் எந்தச் செலவுக்கும் பில் தேவையில்லை. முதலில் ஆப்பில் செலவைச் "
                          "சேர்த்து, பின் பில்லை அனுப்பவும்."),
        "bill_saved": "இணைக்கப்பட்டது: {line}-க்கான பில்.",
        "bl:new": "புதிய பில்: AI படிக்கும்",
        "bd:new": "AI இதைப் படித்து புதிய செலவாகச் சேர்க்கும்",
        "bill_reading": ("பில்லைப் படிக்கிறது… படித்ததை இங்கே அனுப்புவேன். இது உங்கள் வரைவுக் கோரிக்கை "
                         "\"{claim}\"-இல் சேரும்."),
        "bill_read": ("{what}: உங்கள் வரைவுக் கோரிக்கை \"{claim}\"-இல் சேர்க்கப்பட்டது. கோரிக்கையை அனுப்பும் முன் "
                      "ஆப்பில் சரிபார்க்கவும்."),
        "bill_unread": ("பில்லைப் படிக்க முடியவில்லை. அது உங்கள் வரைவுக் கோரிக்கை \"{claim}\"-இல் உள்ளது: ஆப்பில் "
                        "தொகையையும் தேதியையும் நிரப்பவும்."),
        "hr_attached": "டிக்கெட் #{id} உடன் HR-க்கு அனுப்பப்பட்டது.",
        "help_file": "இது எதைப் பற்றியது என HR-க்காக ஒரே செய்தியில் எழுதவும்.",
        "dk:national_id": "தேசிய ID",
        "dd:national_id": "Aadhaar, PAN, வாக்காளர் அட்டை",
        "dk:passport": "பாஸ்போர்ட்",
        "dk:visa": "விசா",
        "dk:residence_id": "Emirates ID/Iqama அட்டை",
        "dk:work_permit": "வேலை அனுமதி",
        "dk:labour_card": "லேபர் கார்டு",
        "dk:driving_licence": "ஓட்டுநர் உரிமம்",
        "dk:trade_certificate": "தொழில் சான்றிதழ்",
        "dd:trade_certificate": "ITI மற்றும் பிற",
        "dk:medical_fitness": "மருத்துவத் தகுதி",
        "dk:other": "மற்றவை",
        "gate_kind": "கேட் பாஸ் எதற்காக?",
        "gk:personal": "சொந்த வேலை",
        "gk:official": "நிறுவன வேலை",
        "gk:medical": "மருத்துவம்",
        "gate_times": "இன்று எப்போது வெளியே சென்று திரும்புவீர்கள் என எழுதவும், உதா. 14:00-16:00.",
        "bad_times": "நேரங்களைப் படிக்க முடியவில்லை. 14:00-16:00 போல எழுதவும்.",
        "gate_reason": "சில வார்த்தைகளில் காரணம் (விருப்பம்), அல்லது தவிர் தட்டவும்.",
        "gate_sent": "உங்கள் மேனேஜருக்கு அனுப்பப்பட்டது: {kind}, இன்று {times}. பதில் இங்கே வரும்.",
        "gate_over": " இது இந்த மாத உங்கள் குறுகிய விடுப்பு மணி நேரத்தைத் தாண்டுகிறது, அதனால் HR பார்க்கும்.",
        "gate_card": "{who}: கேட் பாஸ் ({kind}), {day} {times}. {reason}",
        "gd:approve": "அனுமதி",
        "gd:reject": "நிராகரி",
        "gate_ok": "அனுமதிக்கப்பட்டது: {who}-இன் கேட் பாஸ்.",
        "gate_no": "அனுமதிக்கப்படவில்லை: {who}-இன் கேட் பாஸ்.",
        "visitor_card": "உங்களுக்காக கேட்டில் பார்வையாளர்: {who}. {purpose}",
        "vd:allow": "அனுமதி",
        "vd:no": "இப்போது வேண்டாம்",
        "visitor_ok": "முடிந்தது: கேட்டில் {who}-ஐ உள்ளே விடுவார்கள்.",
        "visitor_no": "முடிந்தது: கேட்டில் {who}-இடம் இப்போது வேண்டாம் எனச் சொல்வார்கள்.",
        "gone": "இதற்கு ஏற்கனவே பதில் அளிக்கப்பட்டது.",
        "first_half": " (முதல் பாதி)",
        "second_half": " (இரண்டாம் பாதி)",
        "reply_number": "எண்ணுடன் பதில் அனுப்பவும்:",
        "lt:short": "குறுகிய",
        "try_again": "மீண்டும் முயலவும்",
        "advance": "முன்பணம்",
        "month:1": "ஜனவரி",
        "month:2": "பிப்ரவரி",
        "month:3": "மார்ச்",
        "month:4": "ஏப்ரல்",
        "month:5": "மே",
        "month:6": "ஜூன்",
        "month:7": "ஜூலை",
        "month:8": "ஆகஸ்ட்",
        "month:9": "செப்டம்பர்",
        "month:10": "அக்டோபர்",
        "month:11": "நவம்பர்",
        "month:12": "டிசம்பர்",
    },
    "te": {
        "test_only": "టెస్ట్ చాట్ జవాబులు మాత్రమే చూపిస్తుంది; ఏదీ ఆమోదించదు, దరఖాస్తు చేయదు, మార్చదు.", "test_no_pay": "టెస్ట్ చాట్ పేస్లిప్ చూపించదు.",
        "menu": "నమస్కారం {name}! మీకు ఏం కావాలి?",
        "menu_button": "మెనూ",
        "m:payslip": "పేస్లిప్",
        "m:balance": "సెలవు బ్యాలెన్స్",
        "m:apply": "సెలవు కోసం దరఖాస్తు",
        "m:myleaves": "నా సెలవు అభ్యర్థనలు",
        "m:attendance": "నా హాజరు",
        "m:holidays": "సెలవు దినాలు",
        "m:claims": "క్లెయిమ్‌లు/అడ్వాన్స్‌లు",
        "m:help": "HRతో మాట్లాడండి",
        "m:approvals": "మీ కోసం వేచి ఉన్నవి",
        "m:gatepass": "గేట్ పాస్",
        "m:training": "నా శిక్షణ",
        "d:training": "పూర్తి చేయాల్సిన కోర్సులు: {n}",
        "d:payslip": "తాజాది, లేదా ఇలా రాయండి: \"payslip October\"",
        "d:approvals": "మీ కోసం వేచి ఉన్నవి: {n}",
        "unknown_number": "ఈ నంబర్ మా దగ్గర నమోదు కాలేదు. దయచేసి HRని సంప్రదించండి.",
        "leaver": "మీ ఉద్యోగం ముగిసింది. దయచేసి HRని సంప్రదించండి.",
        "stopped": "సరే: ఇక మీకు WhatsApp అప్‌డేట్‌లు పంపము. మీరు ఇక్కడ రాయవచ్చు; మళ్లీ ఆన్ చేయడానికి START పంపండి.",
        "started": "సరే: WhatsApp అప్‌డేట్‌లు ఆన్ అయ్యాయి.",
        "not_understood": "క్షమించండి, నాకు అది అర్థం కాలేదు.",
        "too_many": "చాలా ఎక్కువ మెసేజ్‌లు. దయచేసి ఒక గంట తర్వాత ప్రయత్నించండి.",
        "off": "ఇది WhatsAppలో అందుబాటులో లేదు. దయచేసి యాప్ వాడండి లేదా HRని సంప్రదించండి.",
        "no_payslip": "ఇంకా పేస్లిప్ రాలేదు. HR నెల లెక్కలు ఖరారు చేసిన తర్వాత వస్తుంది.",
        "no_payslip_month": "{month} నెలకు పేస్లిప్ లేదు.",
        "payslip": "{month} నెల మీ పేస్లిప్. నికర జీతం: {net}.",
        "payslip_link": "{month} నెల మీ పేస్లిప్. నికర జీతం: {net}. యాప్‌లో తెరవండి.",
        "balance": "మీ సెలవు బ్యాలెన్స్ ({year}):",
        "comp_off": "కాంప్-ఆఫ్",
        "lt": "ఏ సెలవు?",
        "lt:casual": "క్యాజువల్",
        "lt:sick": "అనారోగ్య సెలవు",
        "lt:earned": "ఆర్జిత సెలవు",
        "lt:comp_off": "కాంప్-ఆఫ్",
        "dates": "ఏ తేదీలు? ఉదా. \"12 Dec\", \"12-14 Dec\" లేదా \"tomorrow\".",
        "bad_dates": "ఆ తేదీలు అర్థం కాలేదు. \"12 Dec\" లేదా \"12-14 Dec\" అని రాయండి.",
        "ev:delivery": "ప్రసవ తేదీ (అంచనా లేదా అసలు)? ఉదా. \"12 Jan\".",
        "ev:birth": "బిడ్డ పుట్టిన తేదీ? ఉదా. \"12 Jan\".",
        "ev:adoption": "దత్తత తీసుకున్న తేదీ? ఉదా. \"12 Jan\".",
        "ev:death": "మరణించిన తేదీ? ఉదా. \"5 Dec\".",
        "ev:marriage": "పెళ్లి తేదీ? ఉదా. \"12 Jan\".",
        "bad_event": "ఒక తేదీ పంపండి, ఉదా. \"12 Jan\".",
        "half": "పూర్తి రోజా లేదా సగం రోజా?",
        "hd:full": "పూర్తి రోజు",
        "hd:first": "మొదటి సగం",
        "hd:second": "రెండో సగం",
        "reason": "కారణం (ఐచ్ఛికం): రాయండి, లేదా వదిలేయండి నొక్కండి.",
        "rs:skip": "వదిలేయండి",
        "confirm": "{kind} సెలవు, {dates}{half}. అభ్యర్థన పంపాలా?",
        "cf:yes": "నిర్ధారించండి",
        "cf:no": "రద్దు చేయండి",
        "sent": "పంపాం: మీ {kind} సెలవు అభ్యర్థన ({dates}) మీ మేనేజర్ దగ్గర ఉంది.",
        "sent_lop": ("పంపాం: మీ {kind} సెలవు అభ్యర్థన ({dates}) మీ మేనేజర్ దగ్గర ఉంది. మీ బ్యాలెన్స్ కంటే "
                     "ఎక్కువైన {lop:g} రోజులకు జీతం ఉండదు."),
        "cancelled": "రద్దు చేశాం. ఏదీ పంపలేదు.",
        "error": "పంపలేదు: {msg}",
        "no_leaves": "ఇంకా సెలవు అభ్యర్థనలు లేవు.",
        "myleaves": "మీ చివరి సెలవు అభ్యర్థనలు:",
        "att_today": "ఈరోజు: ఇన్ {inn}, అవుట్ {out}.",
        "att_none": "ఈరోజు: ఇంకా పంచ్ లేదు.",
        "att_month": "{month}: హాజరు {p} రోజులు, ఆలస్యం {l}, సగం రోజు {h}.",
        "no_holidays": "రాబోయే సెలవు దినాలు లేవు.",
        "holidays": "రాబోయే సెలవు దినాలు:",
        "no_claims": "ఇంకా క్లెయిమ్‌లు లేదా అడ్వాన్స్‌లు లేవు.",
        "claims": "మీ క్లెయిమ్‌లు, అడ్వాన్స్‌లు:",
        "help_ask": "HR కోసం మీ ప్రశ్నను ఒకే మెసేజ్‌లో రాయండి.",
        "help_short": "దయచేసి ఇంకొంచెం వివరంగా రాయండి.",
        "ticket": "HRకి పంపాం: టికెట్ #{id}. జవాబు ఇక్కడే వస్తుంది.",
        "no_approvals": "మీ కోసం ఏదీ వేచి లేదు.",
        "approvals": "మీ జవాబు కోసం వేచి ఉన్నవి:",
        "ad": "{who}: {kind} సెలవు, {dates}. {reason}",
        "ad:approve": "ఆమోదించండి",
        "ad:reject": "తిరస్కరించండి",
        "reject_reason": "ఎందుకు తిరస్కరిస్తున్నారు? (ఒకే మెసేజ్)",
        "approved": "ఆమోదించారు: {who} సెలవు ({dates}).",
        "rejected": "తిరస్కరించారు: {who} సెలవు ({dates}).",
        "pending_hr": "మీరు ఆమోదించారు: {who} సెలవు ఇప్పుడు HR కోసం వేచి ఉంది.",
        "status:pending": "వేచి ఉంది",
        "status:pending_hr": "HR కోసం వేచి ఉంది",
        "status:approved": "ఆమోదించారు",
        "status:rejected": "తిరస్కరించారు",
        "file_what": "మీ {what} అందింది. ఇది దేని కోసం?",
        "photo": "ఫోటో",
        "document": "డాక్యుమెంట్",
        "f:doc": "నా ID / డాక్యుమెంట్",
        "f:bill": "క్లెయిమ్ కోసం బిల్",
        "f:hr": "HRకి పంపండి",
        "f:cancel": "రద్దు చేయండి",
        "file_kind": "దయచేసి ఫోటో (JPG, PNG) లేదా PDF పంపండి. వాయిస్ నోట్స్, వీడియోలు, స్టిక్కర్లు ఇక్కడ చదవలేము.",
        "file_big": "ఫైల్ 10 MB కంటే ఎక్కువ ఉంది. దయచేసి చిన్న ఫోటో లేదా PDF పంపండి.",
        "file_failed": "ఫైల్ అందలేదు. దయచేసి మళ్లీ పంపండి.",
        "file_off": "ఇక్కడ ఫైల్స్ తీసుకోలేము. దయచేసి యాప్ వాడండి లేదా HRని సంప్రదించండి.",
        "file_note": "WhatsAppలో పంపిన ఫైల్.",
        "file_dropped": "సరే, ఫైల్ ఉంచలేదు.",
        "doc_kind": "ఇది ఏ డాక్యుమెంట్?",
        "doc_number": "దాని నంబర్ (ఐచ్ఛికం): రాయండి, లేదా వదిలేయండి నొక్కండి.",
        "dn:skip": "వదిలేయండి",
        "doc_expiry": "దాని గడువు తేదీ, ఉదా. 15-03-2027.",
        "bad_date": "ఆ తేదీ అర్థం కాలేదు. 15-03-2027 లాగా రాయండి.",
        "doc_saved": "సేవ్ చేశాం: మీ {kind} తనిఖీ కోసం HR దగ్గర ఉంది. 'నా డాక్యుమెంట్లు'లో చూడవచ్చు.",
        "bill_pick": "ఈ బిల్ ఏ ఖర్చు కోసం?",
        "no_bill_lines": ("డ్రాఫ్ట్ క్లెయిమ్‌లో బిల్ కావాల్సిన ఖర్చు ఏదీ లేదు. ముందు యాప్‌లో ఖర్చు జోడించి, "
                          "తర్వాత బిల్ పంపండి."),
        "bill_saved": "జోడించాం: {line} కోసం బిల్.",
        "bl:new": "కొత్త బిల్: చదివి పెట్టు",
        "bd:new": "AI దాన్ని చదివి కొత్త ఖర్చుగా జోడిస్తుంది",
        "bill_reading": ("బిల్ చదువుతున్నాను… చదివినది ఇక్కడ పంపుతాను. ఇది మీ డ్రాఫ్ట్ క్లెయిమ్ \"{claim}\"లోకి "
                         "వెళ్తుంది."),
        "bill_read": "{what}: మీ డ్రాఫ్ట్ క్లెయిమ్ \"{claim}\"లో జోడించాం. క్లెయిమ్ పంపే ముందు యాప్‌లో చెక్ చేయండి.",
        "bill_unread": "బిల్ చదవలేకపోయాను. ఇది మీ డ్రాఫ్ట్ క్లెయిమ్ \"{claim}\"లో ఉంది: యాప్‌లో మొత్తం, తేదీ నింపండి.",
        "hr_attached": "టికెట్ #{id}తో HRకి పంపాం.",
        "help_file": "ఇది దేని గురించో HR కోసం ఒకే మెసేజ్‌లో రాయండి.",
        "dk:national_id": "జాతీయ ID",
        "dd:national_id": "Aadhaar, PAN, ఓటర్ ID",
        "dk:passport": "పాస్‌పోర్ట్",
        "dk:visa": "వీసా",
        "dk:residence_id": "Emirates ID/Iqama కార్డ్",
        "dk:work_permit": "వర్క్ పర్మిట్",
        "dk:labour_card": "లేబర్ కార్డ్",
        "dk:driving_licence": "డ్రైవింగ్ లైసెన్స్",
        "dk:trade_certificate": "ట్రేడ్ సర్టిఫికెట్",
        "dd:trade_certificate": "ITI, ఇతరాలు",
        "dk:medical_fitness": "మెడికల్ ఫిట్‌నెస్",
        "dk:other": "ఇతరం",
        "gate_kind": "గేట్ పాస్ దేని కోసం?",
        "gk:personal": "సొంత పని",
        "gk:official": "కంపెనీ పని",
        "gk:medical": "వైద్యం",
        "gate_times": "ఈరోజు ఎప్పుడు బయటికి వెళ్లి, ఎప్పుడు తిరిగి వస్తారో రాయండి, ఉదా. 14:00-16:00.",
        "bad_times": "సమయాలు అర్థం కాలేదు. 14:00-16:00 లాగా రాయండి.",
        "gate_reason": "కొన్ని మాటల్లో కారణం (ఐచ్ఛికం), లేదా వదిలేయండి నొక్కండి.",
        "gate_sent": "మీ మేనేజర్‌కి పంపాం: {kind}, ఈరోజు {times}. జవాబు ఇక్కడే వస్తుంది.",
        "gate_over": " ఇది ఈ నెల మీ షార్ట్-లీవ్ గంటలు దాటింది, కాబట్టి HR చూస్తారు.",
        "gate_card": "{who}: గేట్ పాస్ ({kind}), {day} {times}. {reason}",
        "gd:approve": "ఆమోదించండి",
        "gd:reject": "తిరస్కరించండి",
        "gate_ok": "ఆమోదించారు: {who} గేట్ పాస్.",
        "gate_no": "ఆమోదించలేదు: {who} గేట్ పాస్.",
        "visitor_card": "మీ కోసం గేట్ దగ్గర సందర్శకులు: {who}. {purpose}",
        "vd:allow": "అనుమతించండి",
        "vd:no": "ఇప్పుడు కాదు",
        "visitor_ok": "సరే: గేట్ దగ్గర {who}ని లోపలికి పంపుతారు.",
        "visitor_no": "సరే: {who}కి ఇప్పుడు కాదని గేట్ దగ్గర చెబుతారు.",
        "gone": "దీనికి ఇప్పటికే జవాబు ఇచ్చారు.",
        "first_half": " (మొదటి సగం)",
        "second_half": " (రెండో సగం)",
        "reply_number": "నంబర్‌తో జవాబు ఇవ్వండి:",
        "lt:short": "షార్ట్ లీవ్",
        "try_again": "దయచేసి మళ్లీ ప్రయత్నించండి",
        "advance": "అడ్వాన్స్",
        "month:1": "జనవరి",
        "month:2": "ఫిబ్రవరి",
        "month:3": "మార్చి",
        "month:4": "ఏప్రిల్",
        "month:5": "మే",
        "month:6": "జూన్",
        "month:7": "జులై",
        "month:8": "ఆగస్టు",
        "month:9": "సెప్టెంబర్",
        "month:10": "అక్టోబర్",
        "month:11": "నవంబర్",
        "month:12": "డిసెంబర్",
    },
    "kn": {
        "test_only": "ಪರೀಕ್ಷಾ ಚಾಟ್ ಉತ್ತರಗಳನ್ನು ಮಾತ್ರ ತೋರಿಸುತ್ತದೆ; ಯಾವುದನ್ನೂ ಅನುಮೋದಿಸುವುದಿಲ್ಲ, ಅರ್ಜಿ ಹಾಕುವುದಿಲ್ಲ ಅಥವಾ ಬದಲಾಯಿಸುವುದಿಲ್ಲ.", "test_no_pay": "ಪರೀಕ್ಷಾ ಚಾಟ್ ಪೇಸ್ಲಿಪ್ ತೋರಿಸುವುದಿಲ್ಲ.",
        "menu": "ನಮಸ್ಕಾರ {name}! ನಿಮಗೆ ಏನು ಬೇಕು?",
        "menu_button": "ಮೆನು",
        "m:payslip": "ಪೇಸ್ಲಿಪ್",
        "m:balance": "ರಜೆ ಬಾಕಿ",
        "m:apply": "ರಜೆಗೆ ಅರ್ಜಿ",
        "m:myleaves": "ನನ್ನ ರಜೆ ವಿನಂತಿಗಳು",
        "m:attendance": "ನನ್ನ ಹಾಜರಾತಿ",
        "m:holidays": "ರಜಾದಿನಗಳು",
        "m:claims": "ಕ್ಲೇಮ್ ಮತ್ತು ಮುಂಗಡಗಳು",
        "m:help": "HR ಜೊತೆ ಮಾತನಾಡಿ",
        "m:approvals": "ನಿಮಗಾಗಿ ಕಾಯುತ್ತಿವೆ",
        "m:gatepass": "ಗೇಟ್ ಪಾಸ್",
        "m:training": "ನನ್ನ ತರಬೇತಿ",
        "d:training": "ಮುಗಿಸಬೇಕಾದ {n} ಕೋರ್ಸ್(ಗಳು)",
        "d:payslip": "ಇತ್ತೀಚಿನದು, ಅಥವಾ ಬರೆಯಿರಿ ಉದಾ. \"payslip October\"",
        "d:approvals": "{n} ನಿಮಗಾಗಿ ಕಾಯುತ್ತಿವೆ",
        "unknown_number": "ಈ ಸಂಖ್ಯೆ ನಮ್ಮಲ್ಲಿ ನೋಂದಾಯಿಸಿಲ್ಲ. ದಯವಿಟ್ಟು HR ಅನ್ನು ಸಂಪರ್ಕಿಸಿ.",
        "leaver": "ನಿಮ್ಮ ಉದ್ಯೋಗ ಮುಗಿದಿದೆ. ದಯವಿಟ್ಟು HR ಅನ್ನು ಸಂಪರ್ಕಿಸಿ.",
        "stopped": ("ಆಯಿತು: ಇನ್ನು ನಿಮಗೆ WhatsApp ಅಪ್‌ಡೇಟ್‌ಗಳನ್ನು ಕಳುಹಿಸುವುದಿಲ್ಲ. ನೀವು ಇಲ್ಲಿ ಬರೆಯಬಹುದು; ಮತ್ತೆ ಆನ್ "
                    "ಮಾಡಲು START ಕಳುಹಿಸಿ."),
        "started": "ಆಯಿತು: WhatsApp ಅಪ್‌ಡೇಟ್‌ಗಳು ಆನ್ ಆಗಿವೆ.",
        "not_understood": "ಕ್ಷಮಿಸಿ, ನನಗೆ ಅದು ಅರ್ಥವಾಗಲಿಲ್ಲ.",
        "too_many": "ತುಂಬಾ ಸಂದೇಶಗಳು. ದಯವಿಟ್ಟು ಒಂದು ಗಂಟೆಯ ನಂತರ ಪ್ರಯತ್ನಿಸಿ.",
        "off": "ಇದು WhatsApp ನಲ್ಲಿ ಲಭ್ಯವಿಲ್ಲ. ದಯವಿಟ್ಟು ಆ್ಯಪ್ ಬಳಸಿ ಅಥವಾ HR ಅನ್ನು ಸಂಪರ್ಕಿಸಿ.",
        "no_payslip": "ಇನ್ನೂ ಪೇಸ್ಲಿಪ್ ಇಲ್ಲ. HR ತಿಂಗಳನ್ನು ಅಂತಿಮಗೊಳಿಸಿದ ನಂತರ ಬರುತ್ತದೆ.",
        "no_payslip_month": "{month} ತಿಂಗಳಿಗೆ ಪೇಸ್ಲಿಪ್ ಇಲ್ಲ.",
        "payslip": "{month} ತಿಂಗಳ ನಿಮ್ಮ ಪೇಸ್ಲಿಪ್. ನಿವ್ವಳ ಸಂಬಳ: {net}.",
        "payslip_link": "{month} ತಿಂಗಳ ನಿಮ್ಮ ಪೇಸ್ಲಿಪ್. ನಿವ್ವಳ ಸಂಬಳ: {net}. ಆ್ಯಪ್‌ನಲ್ಲಿ ತೆರೆಯಿರಿ.",
        "balance": "ನಿಮ್ಮ ರಜೆ ಬಾಕಿ ({year}):",
        "comp_off": "ಕಾಂಪ್-ಆಫ್",
        "lt": "ಯಾವ ರಜೆ?",
        "lt:casual": "ಸಾಂದರ್ಭಿಕ",
        "lt:sick": "ಅನಾರೋಗ್ಯ",
        "lt:earned": "ಗಳಿಸಿದ ರಜೆ",
        "lt:comp_off": "ಕಾಂಪ್-ಆಫ್",
        "dates": "ಯಾವ ದಿನಾಂಕಗಳು? ಉದಾ. \"12 Dec\", \"12-14 Dec\" ಅಥವಾ \"tomorrow\".",
        "bad_dates": "ಆ ದಿನಾಂಕಗಳನ್ನು ಓದಲು ಆಗಲಿಲ್ಲ. \"12 Dec\" ಅಥವಾ \"12-14 Dec\" ಹಾಗೆ ಬರೆಯಿರಿ.",
        "ev:delivery": "ಹೆರಿಗೆಯ ದಿನಾಂಕ (ನಿರೀಕ್ಷಿತ ಅಥವಾ ನಿಜವಾದ)? ಉದಾ. \"12 Jan\".",
        "ev:birth": "ಮಗು ಹುಟ್ಟಿದ ದಿನಾಂಕ? ಉದಾ. \"12 Jan\".",
        "ev:adoption": "ದತ್ತು ಪಡೆದ ದಿನಾಂಕ? ಉದಾ. \"12 Jan\".",
        "ev:death": "ನಿಧನದ ದಿನಾಂಕ? ಉದಾ. \"5 Dec\".",
        "ev:marriage": "ಮದುವೆಯ ದಿನಾಂಕ? ಉದಾ. \"12 Jan\".",
        "bad_event": "ಒಂದು ದಿನಾಂಕ ಕಳುಹಿಸಿ, ಉದಾ. \"12 Jan\".",
        "half": "ಪೂರ್ಣ ದಿನವೇ ಅಥವಾ ಅರ್ಧ ದಿನವೇ?",
        "hd:full": "ಪೂರ್ಣ ದಿನ",
        "hd:first": "ಮೊದಲಾರ್ಧ",
        "hd:second": "ದ್ವಿತೀಯಾರ್ಧ",
        "reason": "ಕಾರಣ (ಐಚ್ಛಿಕ): ಬರೆಯಿರಿ, ಅಥವಾ ಬಿಟ್ಟುಬಿಡಿ ಒತ್ತಿ.",
        "rs:skip": "ಬಿಟ್ಟುಬಿಡಿ",
        "confirm": "{kind} ರಜೆ, {dates}{half}. ವಿನಂತಿ ಕಳುಹಿಸಬೇಕೇ?",
        "cf:yes": "ದೃಢೀಕರಿಸಿ",
        "cf:no": "ರದ್ದು ಮಾಡಿ",
        "sent": "ಕಳುಹಿಸಲಾಗಿದೆ: ನಿಮ್ಮ {kind} ರಜೆ ವಿನಂತಿ ({dates}) ನಿಮ್ಮ ಮ್ಯಾನೇಜರ್ ಬಳಿ ಇದೆ.",
        "sent_lop": ("ಕಳುಹಿಸಲಾಗಿದೆ: ನಿಮ್ಮ {kind} ರಜೆ ವಿನಂತಿ ({dates}) ನಿಮ್ಮ ಮ್ಯಾನೇಜರ್ ಬಳಿ ಇದೆ. ನಿಮ್ಮ ಬಾಕಿಗಿಂತ "
                     "ಹೆಚ್ಚಿನ {lop:g} ದಿನಕ್ಕೆ ಸಂಬಳ ಸಿಗುವುದಿಲ್ಲ."),
        "cancelled": "ರದ್ದಾಗಿದೆ. ಏನೂ ಕಳುಹಿಸಿಲ್ಲ.",
        "error": "ಕಳುಹಿಸಿಲ್ಲ: {msg}",
        "no_leaves": "ಇನ್ನೂ ಯಾವುದೇ ರಜೆ ವಿನಂತಿ ಇಲ್ಲ.",
        "myleaves": "ನಿಮ್ಮ ಇತ್ತೀಚಿನ ರಜೆ ವಿನಂತಿಗಳು:",
        "att_today": "ಇಂದು: ಒಳಗೆ {inn}, ಹೊರಗೆ {out}.",
        "att_none": "ಇಂದು: ಇನ್ನೂ ಪಂಚ್ ಇಲ್ಲ.",
        "att_month": "{month}: ಹಾಜರು {p} ದಿನ, ತಡ {l}, ಅರ್ಧ ದಿನ {h}.",
        "no_holidays": "ಮುಂದೆ ಯಾವುದೇ ರಜಾದಿನಗಳಿಲ್ಲ.",
        "holidays": "ಮುಂಬರುವ ರಜಾದಿನಗಳು:",
        "no_claims": "ಇನ್ನೂ ಯಾವುದೇ ಕ್ಲೇಮ್ ಅಥವಾ ಮುಂಗಡ ಇಲ್ಲ.",
        "claims": "ನಿಮ್ಮ ಕ್ಲೇಮ್‌ಗಳು ಮತ್ತು ಮುಂಗಡಗಳು:",
        "help_ask": "HR ಗಾಗಿ ನಿಮ್ಮ ಪ್ರಶ್ನೆಯನ್ನು ಒಂದೇ ಸಂದೇಶದಲ್ಲಿ ಬರೆಯಿರಿ.",
        "help_short": "ದಯವಿಟ್ಟು ಸ್ವಲ್ಪ ಹೆಚ್ಚು ಬರೆಯಿರಿ.",
        "ticket": "HR ಗೆ ಕಳುಹಿಸಲಾಗಿದೆ: ಟಿಕೆಟ್ #{id}. ಉತ್ತರ ಇಲ್ಲಿ ಬರುತ್ತದೆ.",
        "no_approvals": "ನಿಮಗಾಗಿ ಏನೂ ಕಾಯುತ್ತಿಲ್ಲ.",
        "approvals": "ನಿಮ್ಮ ಉತ್ತರಕ್ಕಾಗಿ ಕಾಯುತ್ತಿವೆ:",
        "ad": "{who}: {kind} ರಜೆ, {dates}. {reason}",
        "ad:approve": "ಒಪ್ಪಿಗೆ ನೀಡಿ",
        "ad:reject": "ತಿರಸ್ಕರಿಸಿ",
        "reject_reason": "ನೀವು ಯಾಕೆ ತಿರಸ್ಕರಿಸುತ್ತಿದ್ದೀರಿ? (ಒಂದೇ ಸಂದೇಶದಲ್ಲಿ)",
        "approved": "ಒಪ್ಪಿಗೆ ನೀಡಲಾಗಿದೆ: {who} ಅವರ ರಜೆ ({dates}).",
        "rejected": "ತಿರಸ್ಕರಿಸಲಾಗಿದೆ: {who} ಅವರ ರಜೆ ({dates}).",
        "pending_hr": "ನೀವು ಒಪ್ಪಿಗೆ ನೀಡಿದ್ದೀರಿ: {who} ಅವರ ರಜೆ ಈಗ HR ಗಾಗಿ ಕಾಯುತ್ತಿದೆ.",
        "status:pending": "ಕಾಯುತ್ತಿದೆ",
        "status:pending_hr": "HR ಗಾಗಿ ಕಾಯುತ್ತಿದೆ",
        "status:approved": "ಒಪ್ಪಿಗೆ ಸಿಕ್ಕಿದೆ",
        "status:rejected": "ತಿರಸ್ಕರಿಸಲಾಗಿದೆ",
        "file_what": "ನಿಮ್ಮ {what} ಸಿಕ್ಕಿದೆ. ಇದು ಯಾವುದಕ್ಕಾಗಿ?",
        "photo": "ಫೋಟೋ",
        "document": "ದಾಖಲೆ",
        "f:doc": "ನನ್ನ ID / ದಾಖಲೆ",
        "f:bill": "ಕ್ಲೇಮ್‌ನ ಬಿಲ್",
        "f:hr": "HR ಗೆ ಕಳುಹಿಸಿ",
        "f:cancel": "ರದ್ದು ಮಾಡಿ",
        "file_kind": ("ದಯವಿಟ್ಟು ಫೋಟೋ (JPG, PNG) ಅಥವಾ PDF ಕಳುಹಿಸಿ. ವಾಯ್ಸ್ ನೋಟ್, ವೀಡಿಯೊ ಮತ್ತು ಸ್ಟಿಕ್ಕರ್‌ಗಳನ್ನು "
                      "ಇಲ್ಲಿ ಓದಲು ಆಗುವುದಿಲ್ಲ."),
        "file_big": "ಫೈಲ್ 10 MB ಗಿಂತ ದೊಡ್ಡದಿದೆ. ದಯವಿಟ್ಟು ಚಿಕ್ಕ ಫೋಟೋ ಅಥವಾ PDF ಕಳುಹಿಸಿ.",
        "file_failed": "ಫೈಲ್ ಸಿಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮತ್ತೆ ಕಳುಹಿಸಿ.",
        "file_off": "ಇಲ್ಲಿ ಫೈಲ್‌ಗಳನ್ನು ಸ್ವೀಕರಿಸಲು ಆಗುವುದಿಲ್ಲ. ದಯವಿಟ್ಟು ಆ್ಯಪ್ ಬಳಸಿ ಅಥವಾ HR ಅನ್ನು ಸಂಪರ್ಕಿಸಿ.",
        "file_note": "WhatsApp ನಲ್ಲಿ ಕಳುಹಿಸಿದ ಫೈಲ್.",
        "file_dropped": "ಸರಿ, ಫೈಲ್ ಇಟ್ಟುಕೊಂಡಿಲ್ಲ.",
        "doc_kind": "ಇದು ಯಾವ ದಾಖಲೆ?",
        "doc_number": "ಅದರ ಸಂಖ್ಯೆ (ಐಚ್ಛಿಕ): ಬರೆಯಿರಿ, ಅಥವಾ ಬಿಟ್ಟುಬಿಡಿ ಒತ್ತಿ.",
        "dn:skip": "ಬಿಟ್ಟುಬಿಡಿ",
        "doc_expiry": "ಅದರ ಅವಧಿ ಮುಗಿಯುವ ದಿನಾಂಕ, ಉದಾ. 15-03-2027.",
        "bad_date": "ಆ ದಿನಾಂಕ ಓದಲು ಆಗಲಿಲ್ಲ. 15-03-2027 ಹಾಗೆ ಬರೆಯಿರಿ.",
        "doc_saved": "ಉಳಿಸಲಾಗಿದೆ: ನಿಮ್ಮ {kind} ಪರಿಶೀಲನೆಗಾಗಿ HR ಬಳಿ ಇದೆ. ಅದನ್ನು ನನ್ನ ದಾಖಲೆಗಳಲ್ಲಿ ನೋಡುತ್ತೀರಿ.",
        "bill_pick": "ಈ ಬಿಲ್ ಯಾವ ಖರ್ಚಿಗಾಗಿ?",
        "no_bill_lines": ("ಡ್ರಾಫ್ಟ್ ಕ್ಲೇಮ್‌ನಲ್ಲಿ ಯಾವ ಖರ್ಚಿಗೂ ಬಿಲ್ ಬೇಕಿಲ್ಲ. ಮೊದಲು ಆ್ಯಪ್‌ನಲ್ಲಿ ಖರ್ಚು ಸೇರಿಸಿ, ನಂತರ "
                          "ಬಿಲ್ ಕಳುಹಿಸಿ."),
        "bill_saved": "ಲಗತ್ತಿಸಲಾಗಿದೆ: {line} ನ ಬಿಲ್.",
        "bl:new": "ಹೊಸ ಬಿಲ್: ನನಗಾಗಿ ಓದಿ",
        "bd:new": "AI ಇದನ್ನು ಓದಿ ಹೊಸ ಖರ್ಚು ಸೇರಿಸುತ್ತದೆ",
        "bill_reading": ("ಬಿಲ್ ಓದಲಾಗುತ್ತಿದೆ… ನಾನು ಓದಿದ್ದನ್ನು ಇಲ್ಲಿ ಕಳುಹಿಸುತ್ತೇನೆ. ಇದು ನಿಮ್ಮ ಡ್ರಾಫ್ಟ್ ಕ್ಲೇಮ್ "
                         "\"{claim}\" ಗೆ ಹೋಗುತ್ತದೆ."),
        "bill_read": ("{what}: ನಿಮ್ಮ ಡ್ರಾಫ್ಟ್ ಕ್ಲೇಮ್ \"{claim}\" ಗೆ ಸೇರಿಸಲಾಗಿದೆ. ಕ್ಲೇಮ್ ಕಳುಹಿಸುವ ಮೊದಲು "
                      "ಆ್ಯಪ್‌ನಲ್ಲಿ ಪರಿಶೀಲಿಸಿ."),
        "bill_unread": ("ಬಿಲ್ ಓದಲು ಆಗಲಿಲ್ಲ. ಇದು ನಿಮ್ಮ ಡ್ರಾಫ್ಟ್ ಕ್ಲೇಮ್ \"{claim}\" ನಲ್ಲಿ ಇದೆ: ಆ್ಯಪ್‌ನಲ್ಲಿ ಮೊತ್ತ "
                        "ಮತ್ತು ದಿನಾಂಕ ತುಂಬಿರಿ."),
        "hr_attached": "ಟಿಕೆಟ್ #{id} ಜೊತೆ HR ಗೆ ಕಳುಹಿಸಲಾಗಿದೆ.",
        "help_file": "ಇದು ಯಾವುದರ ಬಗ್ಗೆ ಎಂದು HR ಗಾಗಿ ಒಂದೇ ಸಂದೇಶದಲ್ಲಿ ಬರೆಯಿರಿ.",
        "dk:national_id": "ರಾಷ್ಟ್ರೀಯ ID",
        "dd:national_id": "Aadhaar, PAN, ಮತದಾರರ ID",
        "dk:passport": "ಪಾಸ್‌ಪೋರ್ಟ್",
        "dk:visa": "ವೀಸಾ",
        "dk:residence_id": "Emirates ID/Iqama ಕಾರ್ಡ್",
        "dk:work_permit": "ವರ್ಕ್ ಪರ್ಮಿಟ್",
        "dk:labour_card": "ಲೇಬರ್ ಕಾರ್ಡ್",
        "dk:driving_licence": "ಡ್ರೈವಿಂಗ್ ಲೈಸೆನ್ಸ್",
        "dk:trade_certificate": "ಟ್ರೇಡ್ ಪ್ರಮಾಣಪತ್ರ",
        "dd:trade_certificate": "ITI ಮತ್ತು ಇತರೆ",
        "dk:medical_fitness": "ವೈದ್ಯಕೀಯ ಫಿಟ್‌ನೆಸ್",
        "dk:other": "ಇತರೆ",
        "gate_kind": "ಗೇಟ್ ಪಾಸ್ ಯಾವುದಕ್ಕಾಗಿ?",
        "gk:personal": "ವೈಯಕ್ತಿಕ ಕೆಲಸ",
        "gk:official": "ಕಂಪನಿ ಕೆಲಸ",
        "gk:medical": "ವೈದ್ಯಕೀಯ",
        "gate_times": "ಇಂದು ನೀವು ಯಾವಾಗ ಹೊರಗೆ ಹೋಗಿ ಹಿಂತಿರುಗುತ್ತೀರಿ ಎಂದು ಬರೆಯಿರಿ, ಉದಾ. 14:00-16:00.",
        "bad_times": "ಸಮಯಗಳನ್ನು ಓದಲು ಆಗಲಿಲ್ಲ. 14:00-16:00 ಹಾಗೆ ಬರೆಯಿರಿ.",
        "gate_reason": "ಕೆಲವು ಪದಗಳಲ್ಲಿ ಕಾರಣ (ಐಚ್ಛಿಕ), ಅಥವಾ ಬಿಟ್ಟುಬಿಡಿ ಒತ್ತಿ.",
        "gate_sent": "ನಿಮ್ಮ ಮ್ಯಾನೇಜರ್‌ಗೆ ಕಳುಹಿಸಲಾಗಿದೆ: {kind}, ಇಂದು {times}. ಉತ್ತರ ಇಲ್ಲಿ ಬರುತ್ತದೆ.",
        "gate_over": " ಇದು ಈ ತಿಂಗಳ ನಿಮ್ಮ ಶಾರ್ಟ್ ಲೀವ್ ಗಂಟೆಗಳನ್ನು ಮೀರಿದೆ, ಆದ್ದರಿಂದ HR ಇದನ್ನು ನೋಡುತ್ತಾರೆ.",
        "gate_card": "{who}: ಗೇಟ್ ಪಾಸ್ ({kind}), {day} {times}. {reason}",
        "gd:approve": "ಒಪ್ಪಿಗೆ ನೀಡಿ",
        "gd:reject": "ತಿರಸ್ಕರಿಸಿ",
        "gate_ok": "ಒಪ್ಪಿಗೆ ನೀಡಲಾಗಿದೆ: {who} ಅವರ ಗೇಟ್ ಪಾಸ್.",
        "gate_no": "ಒಪ್ಪಿಗೆ ನೀಡಿಲ್ಲ: {who} ಅವರ ಗೇಟ್ ಪಾಸ್.",
        "visitor_card": "ನಿಮಗಾಗಿ ಗೇಟ್‌ನಲ್ಲಿ ಸಂದರ್ಶಕರು: {who}. {purpose}",
        "vd:allow": "ಒಳಗೆ ಬಿಡಿ",
        "vd:no": "ಈಗ ಬೇಡ",
        "visitor_ok": "ಆಯಿತು: ಗೇಟ್‌ನಲ್ಲಿ {who} ಅವರನ್ನು ಒಳಗೆ ಬಿಡುತ್ತಾರೆ.",
        "visitor_no": "ಆಯಿತು: ಗೇಟ್‌ನಲ್ಲಿ {who} ಅವರಿಗೆ ಈಗ ಬೇಡ ಎಂದು ತಿಳಿಸುತ್ತಾರೆ.",
        "gone": "ಇದಕ್ಕೆ ಈಗಾಗಲೇ ಉತ್ತರಿಸಲಾಗಿದೆ.",
        "first_half": " (ಮೊದಲಾರ್ಧ)",
        "second_half": " (ದ್ವಿತೀಯಾರ್ಧ)",
        "reply_number": "ಒಂದು ಸಂಖ್ಯೆಯೊಂದಿಗೆ ಉತ್ತರಿಸಿ:",
        "lt:short": "ಶಾರ್ಟ್ ಲೀವ್",
        "try_again": "ದಯವಿಟ್ಟು ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ",
        "advance": "ಮುಂಗಡ",
        "month:1": "ಜನವರಿ",
        "month:2": "ಫೆಬ್ರವರಿ",
        "month:3": "ಮಾರ್ಚ್",
        "month:4": "ಏಪ್ರಿಲ್",
        "month:5": "ಮೇ",
        "month:6": "ಜೂನ್",
        "month:7": "ಜುಲೈ",
        "month:8": "ಆಗಸ್ಟ್",
        "month:9": "ಸೆಪ್ಟೆಂಬರ್",
        "month:10": "ಅಕ್ಟೋಬರ್",
        "month:11": "ನವೆಂಬರ್",
        "month:12": "ಡಿಸೆಂಬರ್",
    },
    "bn": {
        "test_only": "টেস্ট চ্যাট শুধু উত্তর দেখায়; এটি কিছু অনুমোদন, আবেদন বা পরিবর্তন করে না।", "test_no_pay": "টেস্ট চ্যাট পে-স্লিপ দেখায় না।",
        "menu": "হ্যালো {name}! আপনার কী দরকার?",
        "menu_button": "মেনু",
        "m:payslip": "পে-স্লিপ",
        "m:balance": "ছুটির ব্যালান্স",
        "m:apply": "ছুটি চান",
        "m:myleaves": "আমার ছুটির অনুরোধ",
        "m:attendance": "আমার হাজিরা",
        "m:holidays": "ছুটির দিন",
        "m:claims": "দাবি আর অ্যাডভান্স",
        "m:help": "HR-এর সাথে কথা বলুন",
        "m:approvals": "আপনার অপেক্ষায়",
        "m:gatepass": "গেট পাস",
        "m:training": "আমার ট্রেনিং",
        "d:training": "{n}টি কোর্স শেষ করতে হবে",
        "d:payslip": "সবচেয়ে নতুনটা, বা লিখুন যেমন \"payslip October\"",
        "d:approvals": "{n}টি আপনার অপেক্ষায়",
        "unknown_number": "এই নম্বর আমাদের কাছে নথিভুক্ত নেই। HR-এর সাথে যোগাযোগ করুন।",
        "leaver": "আপনার চাকরি শেষ হয়ে গেছে। HR-এর সাথে যোগাযোগ করুন।",
        "stopped": ("হয়ে গেছে: আমরা আপনাকে আর WhatsApp আপডেট পাঠাব না। এখানে তবুও লিখতে পারেন; আবার চালু করতে "
                    "START পাঠান।"),
        "started": "হয়ে গেছে: WhatsApp আপডেট চালু হয়েছে।",
        "not_understood": "দুঃখিত, বুঝতে পারলাম না।",
        "too_many": "অনেক বেশি মেসেজ। এক ঘণ্টা পরে আবার চেষ্টা করুন।",
        "off": "এটা WhatsApp-এ পাওয়া যায় না। অ্যাপ ব্যবহার করুন বা HR-এর সাথে যোগাযোগ করুন।",
        "no_payslip": "এখনও কোনো পে-স্লিপ নেই। HR মাস চূড়ান্ত করলে আসবে।",
        "no_payslip_month": "{month}-এর কোনো পে-স্লিপ নেই।",
        "payslip": "{month}-এর আপনার পে-স্লিপ। হাতে পাবেন: {net}।",
        "payslip_link": "{month}-এর আপনার পে-স্লিপ। হাতে পাবেন: {net}। অ্যাপে খুলে দেখুন।",
        "balance": "আপনার ছুটির ব্যালান্স ({year}):",
        "comp_off": "কম্প-অফ",
        "lt": "কোন ছুটি?",
        "lt:casual": "ক্যাজুয়াল",
        "lt:sick": "অসুস্থতা",
        "lt:earned": "অর্জিত",
        "lt:comp_off": "কম্প-অফ",
        "dates": "কোন তারিখ? যেমন \"12 Dec\", \"12-14 Dec\" বা \"tomorrow\"।",
        "bad_dates": "তারিখগুলো পড়তে পারলাম না। \"12 Dec\" বা \"12-14 Dec\" লিখে দেখুন।",
        "ev:delivery": "প্রসবের তারিখ (সম্ভাব্য বা আসল)? যেমন \"12 Jan\"।",
        "ev:birth": "শিশুর জন্মের তারিখ? যেমন \"12 Jan\"।",
        "ev:adoption": "দত্তক নেওয়ার তারিখ? যেমন \"12 Jan\"।",
        "ev:death": "মৃত্যুর তারিখ? যেমন \"5 Dec\"।",
        "ev:marriage": "বিয়ের তারিখ? যেমন \"12 Jan\"।",
        "bad_event": "একটি তারিখ পাঠান, যেমন \"12 Jan\"।",
        "half": "পুরো দিন না হাফ-ডে?",
        "hd:full": "পুরো দিন",
        "hd:first": "প্রথম অর্ধেক",
        "hd:second": "দ্বিতীয় অর্ধেক",
        "reason": "কারণ (ঐচ্ছিক): লিখুন, বা বাদ দিন ট্যাপ করুন।",
        "rs:skip": "বাদ দিন",
        "confirm": "{kind} ছুটি, {dates}{half}। অনুরোধ পাঠাব?",
        "cf:yes": "নিশ্চিত করুন",
        "cf:no": "বাতিল করুন",
        "sent": "পাঠানো হয়েছে: আপনার {kind} ছুটির অনুরোধ ({dates}) আপনার ম্যানেজারের কাছে আছে।",
        "sent_lop": ("পাঠানো হয়েছে: আপনার {kind} ছুটির অনুরোধ ({dates}) আপনার ম্যানেজারের কাছে আছে। ব্যালান্সের "
                     "বাইরের {lop:g} দিনের বেতন কাটা যাবে।"),
        "cancelled": "বাতিল হয়েছে। কিছু পাঠানো হয়নি।",
        "error": "পাঠানো হয়নি: {msg}",
        "no_leaves": "এখনও কোনো ছুটির অনুরোধ নেই।",
        "myleaves": "আপনার শেষ ছুটির অনুরোধগুলো:",
        "att_today": "আজ: ঢুকেছেন {inn}, বেরিয়েছেন {out}।",
        "att_none": "আজ: এখনও কোনো পাঞ্চ নেই।",
        "att_month": "{month}: উপস্থিত {p} দিন, দেরি {l}, হাফ-ডে {h}।",
        "no_holidays": "সামনে কোনো ছুটির দিন নেই।",
        "holidays": "সামনের ছুটির দিন:",
        "no_claims": "এখনও কোনো দাবি বা অ্যাডভান্স নেই।",
        "claims": "আপনার দাবি আর অ্যাডভান্স:",
        "help_ask": "HR-এর জন্য আপনার প্রশ্ন একটা মেসেজে লিখুন।",
        "help_short": "আরেকটু বিস্তারিত লিখুন।",
        "ticket": "HR-কে পাঠানো হয়েছে: টিকিট #{id}। উত্তর এখানে পাবেন।",
        "no_approvals": "আপনার জন্য কিছু অপেক্ষা করছে না।",
        "approvals": "আপনার উত্তরের অপেক্ষায়:",
        "ad": "{who}: {kind} ছুটি, {dates}। {reason}",
        "ad:approve": "অনুমোদন করুন",
        "ad:reject": "নামঞ্জুর করুন",
        "reject_reason": "কেন নামঞ্জুর করছেন? (একটা মেসেজে)",
        "approved": "অনুমোদিত: {who}-এর ছুটি ({dates})।",
        "rejected": "নামঞ্জুর: {who}-এর ছুটি ({dates})।",
        "pending_hr": "আপনি অনুমোদন করেছেন: {who}-এর ছুটি এখন HR-এর অপেক্ষায়।",
        "status:pending": "অপেক্ষায়",
        "status:pending_hr": "HR-এর অপেক্ষায়",
        "status:approved": "অনুমোদিত",
        "status:rejected": "নামঞ্জুর",
        "file_what": "আপনার {what} পেয়েছি। এটা কীসের জন্য?",
        "photo": "ছবি",
        "document": "ডকুমেন্ট",
        "f:doc": "আমার ID / ডকুমেন্ট",
        "f:bill": "দাবির বিল",
        "f:hr": "HR-কে পাঠান",
        "f:cancel": "বাতিল করুন",
        "file_kind": "একটা ছবি (JPG, PNG) বা PDF পাঠান। ভয়েস মেসেজ, ভিডিও আর স্টিকার এখানে পড়া যায় না।",
        "file_big": "ফাইলটা 10 MB-এর বেশি। ছোট ছবি বা PDF পাঠান।",
        "file_failed": "ফাইলটা পেলাম না। আবার পাঠান।",
        "file_off": "এখানে ফাইল নেওয়া যায় না। অ্যাপ ব্যবহার করুন বা HR-এর সাথে যোগাযোগ করুন।",
        "file_note": "WhatsApp-এ পাঠানো একটা ফাইল।",
        "file_dropped": "ঠিক আছে, ফাইলটা রাখা হয়নি।",
        "doc_kind": "এটা কোন ডকুমেন্ট?",
        "doc_number": "এর নম্বর (ঐচ্ছিক): লিখুন, বা বাদ দিন ট্যাপ করুন।",
        "dn:skip": "বাদ দিন",
        "doc_expiry": "এর মেয়াদ শেষের তারিখ, যেমন 15-03-2027।",
        "bad_date": "তারিখটা পড়তে পারলাম না। 15-03-2027-এর মতো করে লিখুন।",
        "doc_saved": "সেভ হয়েছে: আপনার {kind} যাচাইয়ের জন্য HR-এর কাছে আছে। আমার ডকুমেন্টে দেখতে পাবেন।",
        "bill_pick": "এই বিলটা কোন খরচের জন্য?",
        "no_bill_lines": "খসড়া দাবির কোনো খরচে বিল লাগবে না। আগে অ্যাপে খরচটা যোগ করুন, তারপর বিল পাঠান।",
        "bill_saved": "জোড়া হয়েছে: {line}-এর বিল।",
        "bl:new": "নতুন বিল: পড়ে দিন",
        "bd:new": "AI এটা পড়ে একটা নতুন খরচ তৈরি করবে",
        "bill_reading": "বিল পড়া হচ্ছে… যা পড়ব এখানে পাঠাব। এটা আপনার খসড়া দাবি \"{claim}\"-এ যাবে।",
        "bill_read": "{what}: আপনার খসড়া দাবি \"{claim}\"-এ যোগ হয়েছে। দাবি পাঠানোর আগে অ্যাপে দেখে নিন।",
        "bill_unread": ("বিলটা পড়তে পারলাম না। এটা আপনার খসড়া দাবি \"{claim}\"-এ আছে: অ্যাপে টাকার পরিমাণ আর "
                        "তারিখ লিখুন।"),
        "hr_attached": "টিকিট #{id}-এর সাথে HR-কে পাঠানো হয়েছে।",
        "help_file": "এটা কী নিয়ে, HR-এর জন্য একটা মেসেজে লিখুন।",
        "dk:national_id": "জাতীয় ID",
        "dd:national_id": "Aadhaar, PAN, ভোটার কার্ড",
        "dk:passport": "পাসপোর্ট",
        "dk:visa": "ভিসা",
        "dk:residence_id": "Emirates ID/Iqama কার্ড",
        "dk:work_permit": "ওয়ার্ক পারমিট",
        "dk:labour_card": "লেবার কার্ড",
        "dk:driving_licence": "ড্রাইভিং লাইসেন্স",
        "dk:trade_certificate": "ট্রেড সার্টিফিকেট",
        "dd:trade_certificate": "ITI আর অন্যান্য",
        "dk:medical_fitness": "মেডিক্যাল ফিটনেস",
        "dk:other": "অন্যান্য",
        "gate_kind": "গেট পাস কীসের জন্য?",
        "gk:personal": "নিজের কাজ",
        "gk:official": "কোম্পানির কাজ",
        "gk:medical": "মেডিক্যাল",
        "gate_times": "আজ কখন বেরোবেন আর ফিরবেন লিখুন, যেমন 14:00-16:00।",
        "bad_times": "সময়গুলো পড়তে পারলাম না। 14:00-16:00-এর মতো করে লিখুন।",
        "gate_reason": "অল্প কথায় কারণ (ঐচ্ছিক), বা বাদ দিন ট্যাপ করুন।",
        "gate_sent": "আপনার ম্যানেজারকে পাঠানো হয়েছে: {kind}, আজ {times}। উত্তর এখানে পাবেন।",
        "gate_over": " এটা এই মাসের শর্ট লিভের ঘণ্টার বেশি, তাই HR দেখবে।",
        "gate_card": "{who}: গেট পাস ({kind}), {day} {times}। {reason}",
        "gd:approve": "অনুমোদন করুন",
        "gd:reject": "নামঞ্জুর করুন",
        "gate_ok": "অনুমোদিত: {who}-এর গেট পাস।",
        "gate_no": "অনুমোদন হয়নি: {who}-এর গেট পাস।",
        "visitor_card": "আপনার জন্য গেটে ভিজিটর: {who}। {purpose}",
        "vd:allow": "আসতে দিন",
        "vd:no": "এখন নয়",
        "visitor_ok": "হয়ে গেছে: গেট {who}-কে ভিতরে আসতে দেবে।",
        "visitor_no": "হয়ে গেছে: গেট {who}-কে এখন নয় বলে দেবে।",
        "gone": "এর উত্তর আগেই দেওয়া হয়েছে।",
        "first_half": " (প্রথম অর্ধেক)",
        "second_half": " (দ্বিতীয় অর্ধেক)",
        "reply_number": "একটা সংখ্যা দিয়ে উত্তর দিন:",
        "lt:short": "শর্ট",
        "try_again": "আবার চেষ্টা করুন",
        "advance": "অ্যাডভান্স",
        "month:1": "জানুয়ারি",
        "month:2": "ফেব্রুয়ারি",
        "month:3": "মার্চ",
        "month:4": "এপ্রিল",
        "month:5": "মে",
        "month:6": "জুন",
        "month:7": "জুলাই",
        "month:8": "আগস্ট",
        "month:9": "সেপ্টেম্বর",
        "month:10": "অক্টোবর",
        "month:11": "নভেম্বর",
        "month:12": "ডিসেম্বর",
    },
    "ml": {
        "test_only": "ടെസ്റ്റ് ചാറ്റ് മറുപടികൾ മാത്രമേ കാണിക്കൂ; ഒന്നും അംഗീകരിക്കുകയോ അപേക്ഷിക്കുകയോ മാറ്റുകയോ ഇല്ല.", "test_no_pay": "ടെസ്റ്റ് ചാറ്റ് പേസ്ലിപ്പ് കാണിക്കില്ല.",
        "menu": "നമസ്കാരം {name}! എന്താണ് വേണ്ടത്?",
        "menu_button": "മെനു",
        "m:payslip": "പേസ്ലിപ്പ്",
        "m:balance": "ലീവ് ബാലൻസ്",
        "m:apply": "ലീവിന് അപേക്ഷിക്കുക",
        "m:myleaves": "എന്റെ ലീവ് അപേക്ഷകൾ",
        "m:attendance": "എന്റെ ഹാജർ",
        "m:holidays": "അവധി ദിനങ്ങൾ",
        "m:claims": "ക്ലെയിമും അഡ്വാൻസും",
        "m:help": "HR-നോട് സംസാരിക്കുക",
        "m:approvals": "നിങ്ങൾ നോക്കേണ്ടവ",
        "m:gatepass": "ഗേറ്റ് പാസ്",
        "m:training": "എന്റെ പരിശീലനം",
        "d:training": "{n} കോഴ്സ് പൂർത്തിയാക്കാനുണ്ട്",
        "d:payslip": "ഏറ്റവും പുതിയത്, അല്ലെങ്കിൽ എഴുതൂ: \"payslip October\"",
        "d:approvals": "{n} എണ്ണം നിങ്ങളെ കാത്തിരിക്കുന്നു",
        "unknown_number": "ഈ നമ്പർ ഞങ്ങളുടെ പക്കൽ രജിസ്റ്റർ ചെയ്തിട്ടില്ല. ദയവായി HR-നെ ബന്ധപ്പെടൂ.",
        "leaver": "നിങ്ങളുടെ ജോലി അവസാനിച്ചു. ദയവായി HR-നെ ബന്ധപ്പെടൂ.",
        "stopped": ("ശരി: ഇനി WhatsApp അപ്ഡേറ്റുകൾ അയയ്ക്കില്ല. നിങ്ങൾക്ക് ഇവിടെ എഴുതാം; വീണ്ടും ഓണാക്കാൻ START "
                    "അയയ്ക്കൂ."),
        "started": "ശരി: WhatsApp അപ്ഡേറ്റുകൾ ഓണാണ്.",
        "not_understood": "ക്ഷമിക്കണം, എനിക്ക് മനസ്സിലായില്ല.",
        "too_many": "സന്ദേശങ്ങൾ വളരെ കൂടുതലാണ്. ഒരു മണിക്കൂർ കഴിഞ്ഞ് വീണ്ടും ശ്രമിക്കൂ.",
        "off": "ഇത് WhatsApp-ൽ ലഭ്യമല്ല. ദയവായി ആപ്പ് ഉപയോഗിക്കൂ, അല്ലെങ്കിൽ HR-നെ ബന്ധപ്പെടൂ.",
        "no_payslip": "ഇതുവരെ പേസ്ലിപ്പ് ഇല്ല. HR മാസം ഫൈനലൈസ് ചെയ്തശേഷം അത് വരും.",
        "no_payslip_month": "{month}-ലെ പേസ്ലിപ്പ് ഇല്ല.",
        "payslip": "{month}-ലെ നിങ്ങളുടെ പേസ്ലിപ്പ്. നെറ്റ് ശമ്പളം: {net}.",
        "payslip_link": "{month}-ലെ നിങ്ങളുടെ പേസ്ലിപ്പ്. നെറ്റ് ശമ്പളം: {net}. ആപ്പിൽ തുറന്നു നോക്കൂ.",
        "balance": "നിങ്ങളുടെ ലീവ് ബാലൻസ് ({year}):",
        "comp_off": "കോമ്പ്-ഓഫ്",
        "lt": "ഏത് ലീവ്?",
        "lt:casual": "കാഷ്വൽ ലീവ്",
        "lt:sick": "സിക്ക് ലീവ്",
        "lt:earned": "ഏൺഡ് ലീവ്",
        "lt:comp_off": "കോമ്പ്-ഓഫ്",
        "dates": "ഏതൊക്കെ തീയതികൾ? ഉദാ: \"12 Dec\", \"12-14 Dec\" അല്ലെങ്കിൽ \"tomorrow\".",
        "bad_dates": "ആ തീയതികൾ മനസ്സിലായില്ല. \"12 Dec\" അല്ലെങ്കിൽ \"12-14 Dec\" എന്ന് എഴുതൂ.",
        "ev:delivery": "പ്രസവ തീയതി (പ്രതീക്ഷിക്കുന്നതോ യഥാർത്ഥമോ)? ഉദാ: \"12 Jan\".",
        "ev:birth": "കുഞ്ഞ് ജനിച്ച തീയതി? ഉദാ: \"12 Jan\".",
        "ev:adoption": "ദത്തെടുത്ത തീയതി? ഉദാ: \"12 Jan\".",
        "ev:death": "മരണ തീയതി? ഉദാ: \"5 Dec\".",
        "ev:marriage": "വിവാഹ തീയതി? ഉദാ: \"12 Jan\".",
        "bad_event": "ഒരു തീയതി അയയ്ക്കൂ, ഉദാ: \"12 Jan\".",
        "half": "മുഴുവൻ ദിവസമോ പകുതി ദിവസമോ?",
        "hd:full": "മുഴുവൻ ദിവസം",
        "hd:first": "ആദ്യ പകുതി",
        "hd:second": "രണ്ടാം പകുതി",
        "reason": "കാരണം (നിർബന്ധമില്ല): എഴുതൂ, അല്ലെങ്കിൽ 'ഒഴിവാക്കുക' അമർത്തൂ.",
        "rs:skip": "ഒഴിവാക്കുക",
        "confirm": "{kind} ലീവ്, {dates}{half}. അപേക്ഷ അയയ്ക്കട്ടെ?",
        "cf:yes": "അയയ്ക്കുക",
        "cf:no": "റദ്ദാക്കുക",
        "sent": "അയച്ചു: നിങ്ങളുടെ {kind} ലീവ് അപേക്ഷ ({dates}) മാനേജർക്ക് കൈമാറി.",
        "sent_lop": ("അയച്ചു: നിങ്ങളുടെ {kind} ലീവ് അപേക്ഷ ({dates}) മാനേജർക്ക് കൈമാറി. ബാലൻസിൽ കൂടുതലുള്ള "
                     "{lop:g} ദിവസം ശമ്പളമില്ലാത്തതായിരിക്കും."),
        "cancelled": "റദ്ദാക്കി. ഒന്നും അയച്ചിട്ടില്ല.",
        "error": "അയച്ചില്ല: {msg}",
        "no_leaves": "ഇതുവരെ ലീവ് അപേക്ഷകളൊന്നുമില്ല.",
        "myleaves": "നിങ്ങളുടെ അവസാന ലീവ് അപേക്ഷകൾ:",
        "att_today": "ഇന്ന്: ഇൻ {inn}, ഔട്ട് {out}.",
        "att_none": "ഇന്ന്: ഇതുവരെ പഞ്ച് ഇല്ല.",
        "att_month": "{month}: ഹാജർ {p} ദിവസം, വൈകി {l}, പകുതി ദിവസം {h}.",
        "no_holidays": "വരാനിരിക്കുന്ന അവധി ദിനങ്ങളൊന്നുമില്ല.",
        "holidays": "വരാനിരിക്കുന്ന അവധി ദിനങ്ങൾ:",
        "no_claims": "ഇതുവരെ ക്ലെയിമുകളോ അഡ്വാൻസുകളോ ഇല്ല.",
        "claims": "നിങ്ങളുടെ ക്ലെയിമുകളും അഡ്വാൻസുകളും:",
        "help_ask": "HR-നോടുള്ള നിങ്ങളുടെ ചോദ്യം ഒറ്റ സന്ദേശത്തിൽ എഴുതൂ.",
        "help_short": "ദയവായി കുറച്ചുകൂടി എഴുതൂ.",
        "ticket": "HR-ന് അയച്ചു: ടിക്കറ്റ് #{id}. മറുപടി ഇവിടെ ലഭിക്കും.",
        "no_approvals": "നിങ്ങൾ നോക്കേണ്ടതായി ഒന്നുമില്ല.",
        "approvals": "നിങ്ങളുടെ മറുപടിക്കായി കാത്തിരിക്കുന്നവ:",
        "ad": "{who}: {kind} ലീവ്, {dates}. {reason}",
        "ad:approve": "അംഗീകരിക്കുക",
        "ad:reject": "നിരസിക്കുക",
        "reject_reason": "എന്തുകൊണ്ട് നിരസിക്കുന്നു? (ഒറ്റ സന്ദേശത്തിൽ)",
        "approved": "അംഗീകരിച്ചു: {who}-ന്റെ ലീവ് ({dates}).",
        "rejected": "നിരസിച്ചു: {who}-ന്റെ ലീവ് ({dates}).",
        "pending_hr": "നിങ്ങൾ അംഗീകരിച്ചു: {who}-ന്റെ ലീവ് ഇനി HR-ന്റെ അംഗീകാരത്തിനായി കാത്തിരിക്കുന്നു.",
        "status:pending": "കാത്തിരിക്കുന്നു",
        "status:pending_hr": "HR-നായി കാത്തിരിക്കുന്നു",
        "status:approved": "അംഗീകരിച്ചു",
        "status:rejected": "നിരസിച്ചു",
        "file_what": "നിങ്ങളുടെ {what} കിട്ടി. ഇത് എന്തിനാണ്?",
        "photo": "ഫോട്ടോ",
        "document": "ഡോക്യുമെന്റ്",
        "f:doc": "എന്റെ ID / രേഖ",
        "f:bill": "ക്ലെയിമിനുള്ള ബിൽ",
        "f:hr": "HR-ന് അയയ്ക്കുക",
        "f:cancel": "റദ്ദാക്കുക",
        "file_kind": ("ദയവായി ഒരു ഫോട്ടോ (JPG, PNG) അല്ലെങ്കിൽ PDF അയയ്ക്കൂ. വോയ്സ് നോട്ട്, വീഡിയോ, സ്റ്റിക്കർ "
                      "എന്നിവ ഇവിടെ വായിക്കാനാവില്ല."),
        "file_big": "ഫയൽ 10 MB-യിൽ കൂടുതലാണ്. ചെറിയ ഫോട്ടോയോ PDF-ഓ അയയ്ക്കൂ.",
        "file_failed": "ഫയൽ കിട്ടിയില്ല. ദയവായി വീണ്ടും അയയ്ക്കൂ.",
        "file_off": "ഇവിടെ ഫയലുകൾ സ്വീകരിക്കാനാവില്ല. ദയവായി ആപ്പ് ഉപയോഗിക്കൂ, അല്ലെങ്കിൽ HR-നെ ബന്ധപ്പെടൂ.",
        "file_note": "WhatsApp വഴി അയച്ച ഫയൽ.",
        "file_dropped": "ശരി, ഫയൽ സൂക്ഷിച്ചില്ല.",
        "doc_kind": "ഇത് ഏത് രേഖയാണ്?",
        "doc_number": "അതിന്റെ നമ്പർ (നിർബന്ധമില്ല): എഴുതൂ, അല്ലെങ്കിൽ 'ഒഴിവാക്കുക' അമർത്തൂ.",
        "dn:skip": "ഒഴിവാക്കുക",
        "doc_expiry": "അതിന്റെ കാലാവധി തീരുന്ന തീയതി, ഉദാ: 15-03-2027.",
        "bad_date": "ആ തീയതി മനസ്സിലായില്ല. 15-03-2027 എന്ന പോലെ എഴുതൂ.",
        "doc_saved": "സേവ് ചെയ്തു: നിങ്ങളുടെ {kind} HR പരിശോധിക്കും. 'എന്റെ ഡോക്യുമെന്റുകൾ' എന്നതിൽ അത് കാണാം.",
        "bill_pick": "ഈ ബിൽ ഏത് ചെലവിനുള്ളതാണ്?",
        "no_bill_lines": ("ഡ്രാഫ്റ്റ് ക്ലെയിമിലെ ഒരു ചെലവിനും ബിൽ ആവശ്യമില്ല. ആദ്യം ആപ്പിൽ ചെലവ് ചേർക്കൂ, "
                          "എന്നിട്ട് ബിൽ അയയ്ക്കൂ."),
        "bill_saved": "ചേർത്തു: {line} എന്നതിനുള്ള ബിൽ.",
        "bl:new": "പുതിയ ബിൽ: AI വായിക്കും",
        "bd:new": "AI ബിൽ വായിച്ച് പുതിയ ചെലവ് ഉണ്ടാക്കും",
        "bill_reading": ("ബിൽ വായിക്കുന്നു… വായിച്ചത് ഇവിടെ അയയ്ക്കാം. ഇത് നിങ്ങളുടെ ഡ്രാഫ്റ്റ് ക്ലെയിം "
                         "\"{claim}\"-ൽ ചേരും."),
        "bill_read": ("{what}: നിങ്ങളുടെ ഡ്രാഫ്റ്റ് ക്ലെയിം \"{claim}\"-ൽ ചേർത്തു. ക്ലെയിം അയയ്ക്കുന്നതിന് മുമ്പ് "
                      "ആപ്പിൽ പരിശോധിക്കൂ."),
        "bill_unread": ("ബിൽ വായിക്കാനായില്ല. അത് നിങ്ങളുടെ ഡ്രാഫ്റ്റ് ക്ലെയിം \"{claim}\"-ൽ ഉണ്ട്: ആപ്പിൽ തുകയും "
                        "തീയതിയും പൂരിപ്പിക്കൂ."),
        "hr_attached": "ടിക്കറ്റ് #{id} ആയി HR-ന് അയച്ചു.",
        "help_file": "ഇത് എന്തിനെക്കുറിച്ചാണെന്ന് HR-നായി ഒറ്റ സന്ദേശത്തിൽ എഴുതൂ.",
        "dk:national_id": "ദേശീയ ID",
        "dd:national_id": "Aadhaar, PAN, വോട്ടർ ID",
        "dk:passport": "പാസ്പോർട്ട്",
        "dk:visa": "വിസ",
        "dk:residence_id": "Emirates ID/Iqama കാർഡ്",
        "dk:work_permit": "വർക്ക് പെർമിറ്റ്",
        "dk:labour_card": "ലേബർ കാർഡ്",
        "dk:driving_licence": "ഡ്രൈവിംഗ് ലൈസൻസ്",
        "dk:trade_certificate": "ട്രേഡ് സർട്ടിഫിക്കറ്റ്",
        "dd:trade_certificate": "ITI-യും മറ്റുള്ളവയും",
        "dk:medical_fitness": "മെഡിക്കൽ ഫിറ്റ്നസ്",
        "dk:other": "മറ്റുള്ളവ",
        "gate_kind": "ഗേറ്റ് പാസ് എന്തിനാണ്?",
        "gk:personal": "സ്വന്തം ആവശ്യം",
        "gk:official": "കമ്പനി ജോലി",
        "gk:medical": "ചികിത്സ",
        "gate_times": "ഇന്ന് പുറത്തുപോകുന്നതും തിരികെ വരുന്നതുമായ സമയം എഴുതൂ, ഉദാ: 14:00-16:00.",
        "bad_times": "ആ സമയം മനസ്സിലായില്ല. 14:00-16:00 എന്ന പോലെ എഴുതൂ.",
        "gate_reason": "കാരണം ചുരുക്കി എഴുതൂ (നിർബന്ധമില്ല), അല്ലെങ്കിൽ 'ഒഴിവാക്കുക' അമർത്തൂ.",
        "gate_sent": "നിങ്ങളുടെ മാനേജർക്ക് അയച്ചു: {kind}, ഇന്ന് {times}. മറുപടി ഇവിടെ ലഭിക്കും.",
        "gate_over": " ഈ മാസത്തെ ഷോർട്ട് ലീവ് സമയം കഴിഞ്ഞതിനാൽ HR ഇത് കാണും.",
        "gate_card": "{who}: ഗേറ്റ് പാസ് ({kind}), {day} {times}. {reason}",
        "gd:approve": "അംഗീകരിക്കുക",
        "gd:reject": "നിരസിക്കുക",
        "gate_ok": "അംഗീകരിച്ചു: {who}-ന്റെ ഗേറ്റ് പാസ്.",
        "gate_no": "അംഗീകരിച്ചില്ല: {who}-ന്റെ ഗേറ്റ് പാസ്.",
        "visitor_card": "നിങ്ങളെ കാണാൻ ഗേറ്റിൽ ഒരാൾ: {who}. {purpose}",
        "vd:allow": "അകത്തേക്ക് വിടുക",
        "vd:no": "ഇപ്പോൾ വേണ്ട",
        "visitor_ok": "ശരി: ഗേറ്റിൽ {who}-നെ അകത്തേക്ക് വിടും.",
        "visitor_no": "ശരി: ഇപ്പോൾ പറ്റില്ലെന്ന് ഗേറ്റിൽ {who}-നെ അറിയിക്കും.",
        "gone": "ഇതിന് ഇതിനകം മറുപടി നൽകിയിട്ടുണ്ട്.",
        "first_half": " (ആദ്യ പകുതി)",
        "second_half": " (രണ്ടാം പകുതി)",
        "reply_number": "ഒരു നമ്പർ ടൈപ്പ് ചെയ്ത് മറുപടി നൽകൂ:",
        "lt:short": "ഷോർട്ട് ലീവ്",
        "try_again": "ദയവായി വീണ്ടും ശ്രമിക്കൂ",
        "advance": "അഡ്വാൻസ്",
        "month:1": "ജനുവരി",
        "month:2": "ഫെബ്രുവരി",
        "month:3": "മാർച്ച്",
        "month:4": "ഏപ്രിൽ",
        "month:5": "മേയ്",
        "month:6": "ജൂൺ",
        "month:7": "ജൂലൈ",
        "month:8": "ഓഗസ്റ്റ്",
        "month:9": "സെപ്റ്റംബർ",
        "month:10": "ഒക്ടോബർ",
        "month:11": "നവംബർ",
        "month:12": "ഡിസംബർ",
    },
    "ur": {
        "test_only": "ٹیسٹ چیٹ صرف جوابات دکھاتی ہے؛ یہ کچھ بھی منظور، درخواست یا تبدیل نہیں کرتی۔", "test_no_pay": "ٹیسٹ چیٹ پے سلپ نہیں دکھاتی۔",
        "menu": "السلام علیکم {name}! آپ کو کیا چاہیے؟",
        "menu_button": "مینو",
        "m:payslip": "پے سلپ",
        "m:balance": "چھٹیوں کا بیلنس",
        "m:apply": "چھٹی کی درخواست",
        "m:myleaves": "میری چھٹی کی درخواستیں",
        "m:attendance": "میری حاضری",
        "m:holidays": "چھٹیاں",
        "m:claims": "کلیم اور ایڈوانس",
        "m:help": "HR سے بات کریں",
        "m:approvals": "آپ کا انتظار",
        "m:gatepass": "گیٹ پاس",
        "m:training": "میری ٹریننگ",
        "d:training": "{n} کورس مکمل کرنے ہیں",
        "d:payslip": "تازہ ترین، یا لکھیں جیسے \"payslip October\"",
        "d:approvals": "{n} آپ کے انتظار میں",
        "unknown_number": "یہ نمبر ہمارے پاس درج نہیں۔ براہ کرم HR سے رابطہ کریں۔",
        "leaver": "آپ کی ملازمت ختم ہو چکی ہے۔ براہ کرم HR سے رابطہ کریں۔",
        "stopped": ("ہو گیا: ہم آپ کو WhatsApp پر اپ ڈیٹ نہیں بھیجیں گے۔ آپ پھر بھی یہاں لکھ سکتے ہیں؛ دوبارہ "
                    "چالو کرنے کے لیے START بھیجیں۔"),
        "started": "ہو گیا: WhatsApp اپ ڈیٹ چالو ہیں۔",
        "not_understood": "معاف کیجیے، میں یہ نہیں سمجھ سکا۔",
        "too_many": "بہت زیادہ پیغام۔ براہ کرم ایک گھنٹے بعد کوشش کریں۔",
        "off": "یہ WhatsApp پر دستیاب نہیں۔ براہ کرم ایپ استعمال کریں یا HR سے رابطہ کریں۔",
        "no_payslip": "ابھی کوئی پے سلپ نہیں۔ HR کے مہینہ فائنل کرنے پر آئے گی۔",
        "no_payslip_month": "{month} کی کوئی پے سلپ نہیں۔",
        "payslip": "{month} کی آپ کی پے سلپ۔ خالص تنخواہ: {net}۔",
        "payslip_link": "{month} کی آپ کی پے سلپ۔ خالص تنخواہ: {net}۔ اسے ایپ میں کھولیں۔",
        "balance": "آپ کی چھٹیوں کا بیلنس ({year}):",
        "comp_off": "کمپ آف",
        "lt": "کون سی چھٹی؟",
        "lt:casual": "عام",
        "lt:sick": "بیماری",
        "lt:earned": "کمائی ہوئی",
        "lt:comp_off": "کمپ آف",
        "dates": "کون سی تاریخیں؟ جیسے \"12 Dec\"، \"12-14 Dec\" یا \"tomorrow\"۔",
        "bad_dates": "یہ تاریخیں پڑھی نہیں جا سکیں۔ \"12 Dec\" یا \"12-14 Dec\" لکھ کر دیکھیں۔",
        "ev:delivery": "زچگی کی تاریخ (متوقع یا اصل)؟ جیسے \"12 Jan\"۔",
        "ev:birth": "بچے کی پیدائش کی تاریخ؟ جیسے \"12 Jan\"۔",
        "ev:adoption": "گود لینے کی تاریخ؟ جیسے \"12 Jan\"۔",
        "ev:death": "وفات کی تاریخ؟ جیسے \"5 Dec\"۔",
        "ev:marriage": "شادی کی تاریخ؟ جیسے \"12 Jan\"۔",
        "bad_event": "ایک تاریخ بھیجیں، جیسے \"12 Jan\"۔",
        "half": "پورا دن یا آدھا دن؟",
        "hd:full": "پورا دن",
        "hd:first": "پہلا آدھا",
        "hd:second": "دوسرا آدھا",
        "reason": "وجہ (اختیاری): لکھیں، یا \"چھوڑیں\" پر ٹیپ کریں۔",
        "rs:skip": "چھوڑیں",
        "confirm": "{kind} چھٹی، {dates}{half}۔ درخواست بھیجیں؟",
        "cf:yes": "تصدیق کریں",
        "cf:no": "منسوخ کریں",
        "sent": "بھیج دی: آپ کی {kind} چھٹی کی درخواست ({dates}) آپ کے مینیجر کے پاس ہے۔",
        "sent_lop": ("بھیج دی: آپ کی {kind} چھٹی کی درخواست ({dates}) آپ کے مینیجر کے پاس ہے۔ بیلنس سے زیادہ "
                     "{lop:g} دن بغیر تنخواہ ہوں گے۔"),
        "cancelled": "منسوخ۔ کچھ نہیں بھیجا گیا۔",
        "error": "نہیں بھیجی گئی: {msg}",
        "no_leaves": "ابھی چھٹی کی کوئی درخواست نہیں۔",
        "myleaves": "آپ کی آخری چھٹی کی درخواستیں:",
        "att_today": "آج: آئے {inn}، گئے {out}۔",
        "att_none": "آج: ابھی کوئی پنچ نہیں۔",
        "att_month": "{month}: حاضر {p} دن، دیر {l}، آدھا دن {h}۔",
        "no_holidays": "آگے کوئی چھٹی نہیں۔",
        "holidays": "آنے والی چھٹیاں:",
        "no_claims": "ابھی کوئی کلیم یا ایڈوانس نہیں۔",
        "claims": "آپ کے کلیم اور ایڈوانس:",
        "help_ask": "HR کے لیے اپنا سوال ایک پیغام میں لکھیں۔",
        "help_short": "براہ کرم تھوڑا اور لکھیں۔",
        "ticket": "HR کو بھیج دیا: ٹکٹ #{id}۔ جواب آپ کو یہیں ملے گا۔",
        "no_approvals": "کچھ بھی آپ کا انتظار نہیں کر رہا۔",
        "approvals": "آپ کے جواب کا انتظار:",
        "ad": "{who}: {kind} چھٹی، {dates}۔ {reason}",
        "ad:approve": "منظور کریں",
        "ad:reject": "نامنظور کریں",
        "reject_reason": "آپ اسے کیوں نامنظور کر رہے ہیں؟ (ایک پیغام)",
        "approved": "منظور: {who} کی چھٹی ({dates})۔",
        "rejected": "نامنظور: {who} کی چھٹی ({dates})۔",
        "pending_hr": "آپ نے منظور کیا: {who} کی چھٹی اب HR کے انتظار میں ہے۔",
        "status:pending": "انتظار میں",
        "status:pending_hr": "HR کا انتظار",
        "status:approved": "منظور",
        "status:rejected": "نامنظور",
        "file_what": "آپ کی {what} مل گئی۔ یہ کس لیے ہے؟",
        "photo": "فوٹو",
        "document": "دستاویز",
        "f:doc": "میرا ID / دستاویز",
        "f:bill": "کلیم کا بل",
        "f:hr": "HR کو بھیجیں",
        "f:cancel": "منسوخ کریں",
        "file_kind": "براہ کرم فوٹو (JPG، PNG) یا PDF بھیجیں۔ وائس نوٹ، ویڈیو اور اسٹیکر یہاں نہیں پڑھے جا سکتے۔",
        "file_big": "فائل 10 MB سے بڑی ہے۔ براہ کرم چھوٹی فوٹو یا PDF بھیجیں۔",
        "file_failed": "فائل نہیں مل سکی۔ براہ کرم دوبارہ بھیجیں۔",
        "file_off": "یہاں فائلیں نہیں لی جا سکتیں۔ براہ کرم ایپ استعمال کریں یا HR سے رابطہ کریں۔",
        "file_note": "WhatsApp پر بھیجی گئی فائل۔",
        "file_dropped": "ٹھیک ہے، فائل نہیں رکھی گئی۔",
        "doc_kind": "یہ کون سی دستاویز ہے؟",
        "doc_number": "اس کا نمبر (اختیاری): لکھیں، یا \"چھوڑیں\" پر ٹیپ کریں۔",
        "dn:skip": "چھوڑیں",
        "doc_expiry": "اس کے ختم ہونے کی تاریخ، جیسے 15-03-2027۔",
        "bad_date": "یہ تاریخ پڑھی نہیں جا سکی۔ ایسے لکھیں: 15-03-2027۔",
        "doc_saved": "محفوظ ہو گیا: آپ کی {kind} جانچ کے لیے HR کے پاس ہے۔ یہ آپ کو \"میری دستاویزات\" میں دکھے گی۔",
        "bill_pick": "یہ بل کس خرچ کا ہے؟",
        "no_bill_lines": "ڈرافٹ کلیم میں کسی خرچ کو بل کی ضرورت نہیں۔ پہلے ایپ میں خرچ شامل کریں، پھر بل بھیجیں۔",
        "bill_saved": "لگا دیا: {line} کا بل۔",
        "bl:new": "نیا بل: میرے لیے پڑھیں",
        "bd:new": "AI اسے پڑھ کر نیا خرچ بناتا ہے",
        "bill_reading": ("بل پڑھ رہے ہیں… جو پڑھا وہ میں آپ کو یہیں بھیجوں گا۔ یہ آپ کے ڈرافٹ کلیم \"{claim}\" "
                         "میں جائے گا۔"),
        "bill_read": "{what}: آپ کے ڈرافٹ کلیم \"{claim}\" میں شامل ہو گیا۔ کلیم بھیجنے سے پہلے ایپ میں چیک کر لیں۔",
        "bill_unread": "بل پڑھا نہیں جا سکا۔ یہ آپ کے ڈرافٹ کلیم \"{claim}\" میں ہے: ایپ میں رقم اور تاریخ بھریں۔",
        "hr_attached": "ٹکٹ #{id} کے ساتھ HR کو بھیج دیا۔",
        "help_file": "HR کے لیے ایک پیغام میں لکھیں کہ یہ کس بارے میں ہے۔",
        "dk:national_id": "قومی ID",
        "dd:national_id": "Aadhaar، PAN، ووٹر ID",
        "dk:passport": "پاسپورٹ",
        "dk:visa": "ویزا",
        "dk:residence_id": "Emirates ID / اقامہ",
        "dk:work_permit": "ورک پرمٹ",
        "dk:labour_card": "لیبر کارڈ",
        "dk:driving_licence": "ڈرائیونگ لائسنس",
        "dk:trade_certificate": "ٹریڈ سرٹیفکیٹ",
        "dd:trade_certificate": "ITI اور دیگر",
        "dk:medical_fitness": "میڈیکل فٹنس",
        "dk:other": "دیگر",
        "gate_kind": "گیٹ پاس کس لیے ہے؟",
        "gk:personal": "ذاتی کام",
        "gk:official": "کمپنی کا کام",
        "gk:medical": "میڈیکل",
        "gate_times": "لکھیں کہ آج کب باہر جائیں گے اور کب واپس آئیں گے، جیسے 14:00-16:00۔",
        "bad_times": "وقت پڑھا نہیں جا سکا۔ ایسے لکھیں: 14:00-16:00۔",
        "gate_reason": "چند الفاظ میں وجہ (اختیاری)، یا \"چھوڑیں\" پر ٹیپ کریں۔",
        "gate_sent": "آپ کے مینیجر کو بھیج دیا: {kind}، آج {times}۔ جواب آپ کو یہیں ملے گا۔",
        "gate_over": " یہ اس مہینے کے آپ کے شارٹ لیو کے گھنٹوں سے زیادہ ہے، اس لیے HR اسے دیکھے گا۔",
        "gate_card": "{who}: گیٹ پاس ({kind})، {day} {times}۔ {reason}",
        "gd:approve": "منظور کریں",
        "gd:reject": "نامنظور کریں",
        "gate_ok": "منظور: {who} کا گیٹ پاس۔",
        "gate_no": "منظور نہیں ہوا: {who} کا گیٹ پاس۔",
        "visitor_card": "گیٹ پر آپ کے لیے مہمان: {who}۔ {purpose}",
        "vd:allow": "آنے دیں",
        "vd:no": "ابھی نہیں",
        "visitor_ok": "ہو گیا: گیٹ پر {who} کو اندر آنے دیا جائے گا۔",
        "visitor_no": "ہو گیا: گیٹ پر {who} کو \"ابھی نہیں\" کہہ دیا جائے گا۔",
        "gone": "اس کا جواب پہلے ہی دیا جا چکا ہے۔",
        "first_half": " (پہلا آدھا)",
        "second_half": " (دوسرا آدھا)",
        "reply_number": "نمبر لکھ کر جواب دیں:",
        "lt:short": "مختصر",
        "try_again": "براہ کرم دوبارہ کوشش کریں",
        "advance": "ایڈوانس",
        "month:1": "جنوری",
        "month:2": "فروری",
        "month:3": "مارچ",
        "month:4": "اپریل",
        "month:5": "مئی",
        "month:6": "جون",
        "month:7": "جولائی",
        "month:8": "اگست",
        "month:9": "ستمبر",
        "month:10": "اکتوبر",
        "month:11": "نومبر",
        "month:12": "دسمبر",
    },
}
KEYWORDS = [  # the first that matches a word of the message wins
    ("stop", {"stop", "unsubscribe"}),
    ("start", {"start", "chalu"}),
    ("menu", {"menu", "hi", "hii", "hello", "hey", "namaste", "namaskar", "salaam", "salam", "0", "मेनू", "नमस्ते",
              "مرحبا", "القائمة", "السلام"} | WORDS["hello"] | WORDS["menu"]),
    ("m:approvals", {"approve", "approval", "approvals", "मंज़ूरी", "موافقة"}),
    ("m:balance", {"balance", "बैलेंस", "रसद", "رصيد"}),
    ("m:myleaves", {"status", "myleave", "myleaves", "requests"}),
    ("m:payslip", {"payslip", "payslips", "slip", "salary", "tankhwah", "tankha", "tankhaa", "vetan", "pagar",
                   "पे-स्लिप", "वेतन", "तनख्वाह", "पगार", "راتب", "قسيمة"} | WORDS["payslip"]),
    ("m:holidays", {"holiday", "holidays", "चुट्टियाँ", "छुट्टियाँ", "عطلة", "العطلات"}),
    ("m:apply", {"leave", "chhutti", "chutti", "chuti", "छुट्टी", "إجازة", "اجازة"} | WORDS["leave"]),
    ("m:attendance", {"attendance", "hajri", "haziri", "hajiri", "punch", "हाज़िरी", "हाजिरी", "حضور"}),
    ("m:claims", {"claim", "claims", "advance", "reimbursement", "क्लेम", "एडवांस", "مطالبة", "سلفة"}),
    ("m:help", {"hr", "help", "madad", "complaint", "ticket", "मदद", "شكوى", "مساعدة"}),
    ("m:gatepass", {"gate", "gatepass", "pass", "गेट", "بوابة", "خروج"}),
    ("m:training", {"training", "trainings", "course", "courses", "induction", "ट्रेनिंग", "प्रशिक्षण", "تدريب", "دورة"}),
]
MONTHS = {m.lower(): i for i, m in enumerate(month_name) if m} | {m.lower(): i for i, m in enumerate(month_abbr) if m}


# ─────────────────────────────────────────────────────────────── settings

def settings_of(db: Session) -> dict:
    row = db.get(AppSetting, KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    out = json.loads(json.dumps(DEFAULTS))
    for k, v in saved.items():
        out[k] = {**out[k], **v} if isinstance(out.get(k), dict) and isinstance(v, dict) else v
    return out


def save_settings(db: Session, changes: dict, app_secret: str | None = None) -> dict:
    cur = settings_of(db)
    if not cur.get("verify_token"):
        cur["verify_token"] = secrets.token_urlsafe(24)
    if changes.get("enabled") is not None:
        cur["enabled"] = bool(changes["enabled"])
    for f, on in (changes.get("features") or {}).items():
        if f in FEATURES:
            cur["features"][f] = bool(on)
    if changes.get("keep_days") is not None:
        if not 7 <= int(changes["keep_days"]) <= 3650:
            raise HTTPException(422, [{"loc": ["body", "keep_days"], "msg": "7 to 3,650 days", "type": "value_error"}])
        cur["keep_days"] = int(changes["keep_days"])
    if changes.get("new_verify_token"):
        cur["verify_token"] = secrets.token_urlsafe(24)
    for key, value in ((KEY, json.dumps(cur)), (APP_SECRET, secretbox.seal(app_secret) if app_secret else None)):
        if value is None:
            continue
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=value))
        else:
            row.value = value
    db.commit()
    return cur


def app_secret(db: Session) -> str | None:
    row = db.get(AppSetting, APP_SECRET)
    return secretbox.open_(row.value) if row and row.value else None


# ─────────────────────────────────────────────────────────────── signatures and payloads

def verify_meta(raw: bytes, header: str | None, secret: str | None) -> bool:
    if not secret or not header or not header.startswith("sha256="):
        return False
    want = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want.encode(), header[7:].strip().encode())


def verify_twilio(url: str, form: dict, header: str | None, token: str | None) -> bool:
    if not token or not header:
        return False
    data = url + "".join(k + str(form[k]) for k in sorted(form))
    want = base64.b64encode(hmac.new(token.encode(), data.encode(), hashlib.sha1).digest()).decode()
    return hmac.compare_digest(want.encode(), header.strip().encode())


def parse_meta(payload: dict) -> tuple[list[dict], list[dict]]:
    """(messages [{from, id, text, option}], statuses [{id, status, error}]) of a Cloud API webhook call."""
    msgs, stats = [], []
    for entry in payload.get("entry") or []:
        for ch in entry.get("changes") or []:
            v = ch.get("value") or {}
            for m in v.get("messages") or []:
                t, text, opt = m.get("type"), "", None
                if t == "text":
                    text = (m.get("text") or {}).get("body") or ""
                elif t == "interactive":
                    i = m.get("interactive") or {}
                    r = i.get("button_reply") or i.get("list_reply") or {}
                    opt, text = r.get("id"), r.get("title") or ""
                elif t == "button":
                    b = m.get("button") or {}
                    text = b.get("text") or b.get("payload") or ""
                media = wa_media.from_meta(m)
                if media and not text:
                    text = media.get("caption") or ""
                msgs.append({"from": "+" + str(m.get("from") or "").lstrip("+"), "id": m.get("id"), "text": text,
                             "option": opt, "type": t, "media": media})
            for s in v.get("statuses") or []:
                err = ((s.get("errors") or [{}])[0] or {})
                stats.append({"id": s.get("id"), "status": s.get("status"),
                              "error": err.get("title") or err.get("message")})
    return msgs, stats


# ─────────────────────────────────────────────────────────────── who it is

def _digits(p: str | None) -> str:
    return re.sub(r"\D", "", p or "")


def find_people(db: Session, phone: str) -> list[Employee]:
    from app.services import org_scope
    d = _digits(phone)
    if len(d) < 7:
        return []
    out = []
    for e in (db.query(Employee).execution_options(skip_scope=True)
              .filter(Employee.phone.isnot(None), Employee.phone.like(f"%{d[-4:]}%"))):
        ent = org_scope.entity_of(db, e)
        if _digits(messaging.e164(e.phone, ent.country if ent else None)) == d:
            out.append(e)
    return out


def _lang(e: Employee | None) -> str:
    return e.language if e is not None and e.language in T else "en"


def _t(lang: str, key: str, **kw) -> str:
    s = T.get(lang, T["en"]).get(key) or T["en"].get(key) or key
    return s.format(**kw) if kw else s


def _text(s: str) -> dict:
    return {"kind": "text", "text": s}


def _opts(lang: str, text: str, ids: list[str], titles: dict | None = None, descs: dict | None = None) -> dict:
    return {"kind": "options", "text": text, "button": _t(lang, "menu_button"),
            "options": [(i, (titles or {}).get(i) or _t(lang, i), (descs or {}).get(i)) for i in ids]}


# ─────────────────────────────────────────────────────────────── one message in

_TEST_CHAT = contextvars.ContextVar("wa_test_chat", default=False)


def _test_chat() -> bool:
    """HR's test chat: replies only, never an approval, a request, a file or a consent change."""
    return _TEST_CHAT.get()


def handle(db: Session, phone: str, text: str | None, option_id: str | None = None, message_id: str | None = None,
           provider: str = "test", as_employee: Employee | None = None, media: dict | None = None) -> list[dict]:
    """The replies to one message (none for a duplicate, or past the hourly limit). `as_employee`: HR's test chat.
    `media` (roadmap 32): a photo / file (wa_media), downloaded only for a known employee or Meera's applicant."""
    token = _TEST_CHAT.set(as_employee is not None)
    try:
        return _handle(db, phone, text, option_id, message_id, provider, as_employee, media)
    finally:
        _TEST_CHAT.reset(token)


def _handle(db: Session, phone: str, text: str | None, option_id: str | None, message_id: str | None,
            provider: str, as_employee: Employee | None, media: dict | None) -> list[dict]:
    cfg = settings_of(db)
    text = (text or "").strip()[:1000]
    now = datetime.utcnow()
    if message_id and db.query(MessageLog.id).filter(MessageLog.direction == "in",
                                                     MessageLog.provider_id == message_id).first():
        return []
    people = [as_employee] if as_employee is not None else find_people(db, phone)
    active = [e for e in people if e.is_active]
    emp = active[0] if len(active) == 1 else None
    db.add(MessageLog(employee_id=emp.id if emp else None, channel="whatsapp", to=phone[:20], event="inbound",
                      language=_lang(emp), body=_in_body(text, option_id, media), status="received",
                      provider=provider[:10],
                      provider_id=message_id, direction="in", sent_at=now))
    db.commit()
    recent = (db.query(MessageLog).filter(MessageLog.direction == "in", MessageLog.to == phone[:20],
                                          MessageLog.created_at >= now - timedelta(hours=1)).count())
    if recent > int(cfg["per_hour"]) and as_employee is None:          # HR's test chat: no limit
        return [_text(_t(_lang(emp), "too_many"))] if recent == int(cfg["per_hour"]) + 1 else []
    if emp is None:
        if not active and as_employee is None:          # roadmap 29 D: a job seeker (or a leaver asking for jobs)
            from app.services import meera
            try:
                if not people or meera.wants(db, phone, text):
                    out = meera.handle_whatsapp(db, phone, text, option_id, media=media)
                    if out is not None:
                        return out
            except Exception as err:  # noqa: BLE001
                db.rollback()
                print(f"[WA] Meera {phone[-4:]}: {err}")
        return [_text(_t("en", "leaver" if people and len(active) == 0 else "unknown_number"))]
    lang = _lang(emp)
    s = _session(db, phone, emp, now)
    words = set(re.findall(rf"[\w{LETTERS}-]+", text.lower()))
    if option_id is None and text.isdigit() and s.data.get("opts"):
        n = int(text)
        if 1 <= n <= len(s.data["opts"]):
            option_id = s.data["opts"][n - 1]
    cmd = option_id
    if cmd is None and s.step in TEXT_STEPS:              # a step waiting for words: only "menu" / "stop" break out
        low = text.lower()
        is_menu = low in ("menu", "0", "मेनू", "القائمة") or low in WORDS["menu"]
        cmd = "stop" if low == "stop" else "menu" if is_menu else None
    elif cmd is None:
        for name, keys in KEYWORDS:
            if words & keys:
                cmd = name
                break
    if cmd in ("stop", "start") and _test_chat():
        return [_text(_t(lang, "test_only"))]
    if cmd == "stop":
        emp.whatsapp_opt_in = False
        _reset(s)
        db.commit()
        return [_text(_t(lang, "stopped"))]
    if cmd == "start":
        emp.whatsapp_opt_in, emp.whatsapp_opt_in_at = True, now
        db.commit()
        return [_text(_t(lang, "started")), menu(db, emp, s, cfg)]
    try:
        if media is not None:
            out = _file_in(db, emp, s, cfg, media, text)
        elif cmd in ("menu", None) and not s.step:
            out = ([] if cmd == "menu" else [_text(_t(lang, "not_understood"))]) + [menu(db, emp, s, cfg)]
        elif cmd and cmd.startswith("m:"):
            _reset(s)
            out = _feature(db, emp, s, cfg, cmd[2:], text)
        elif cmd == "menu":
            _reset(s)
            out = [menu(db, emp, s, cfg)]
        else:
            out = _step(db, emp, s, cfg, option_id, text)
    except Exception as err:  # noqa: BLE001  (a worker never sees a server error)
        db.rollback()
        print(f"[WA] {phone[-4:]}: {err}")
        s = _session(db, phone, emp, now)
        _reset(s)
        out = [_text(_t(lang, "error", msg=_t(lang, "try_again")))]
    s.expires_at = now + timedelta(minutes=STEP_MINUTES)
    s.updated_at = now
    db.commit()
    return out


def _session(db: Session, phone: str, emp: Employee, now: datetime) -> WaSession:
    s = db.query(WaSession).filter(WaSession.phone == phone[:20]).first()
    if s is None:
        s = WaSession(phone=phone[:20], employee_id=emp.id, data={})
        db.add(s)
        db.flush()
    if s.employee_id != emp.id or (s.expires_at and s.expires_at < now):
        s.employee_id, s.step, s.data = emp.id, None, {}
    return s


def _reset(s: WaSession) -> None:
    s.step, s.data = None, {}


def _set(s: WaSession, step: str | None, **data) -> None:
    s.step, s.data = step, {**(s.data or {}), **data}


def _offer(s: WaSession, reply: dict) -> dict:
    s.data = {**(s.data or {}), "opts": [o[0] for o in reply.get("options") or []]}
    return reply


def _pending_for(db: Session, emp: Employee) -> list:
    from app.core.permissions import TEAM_LEAVE_APPROVE, permissions_for_user
    from app.models.leave import LeaveRequest
    if TEAM_LEAVE_APPROVE not in permissions_for_user(emp):
        return []
    reports = [i for (i,) in db.query(Employee.id).filter(Employee.reporting_manager_id == emp.id,
                                                          Employee.is_active == True)]  # noqa: E712
    if not reports:
        return []
    from app.services import leave_policy
    from app.services.approval_routes import unrouted       # §78 A: a routed leave is decided in the app
    return (db.query(LeaveRequest).filter(LeaveRequest.employee_id.in_(reports), LeaveRequest.status == "pending",
                                          leave_policy.not_lapsed(db, emp))
            .filter(unrouted("leave", LeaveRequest.id))
            .order_by(LeaveRequest.start_date).limit(10).all())


def menu(db: Session, emp: Employee, s: WaSession, cfg: dict) -> dict:
    lang = _lang(emp)
    ids = [f"m:{f}" for f in FEATURES if cfg["features"].get(f) and f not in NOT_IN_MENU and f not in WHEN_DUE]
    descs = {"m:payslip": _t(lang, "d:payslip")}
    if cfg["features"].get("training"):
        from app.services import learning
        n = learning.wa_due_count(db, emp)
        if n:
            ids.insert(0, "m:training")
            descs["m:training"] = _t(lang, "d:training", n=n)
    if cfg["features"].get("approvals"):
        n = len(_approval_rows(db, emp, lang))
        if n:
            ids.append("m:approvals")
            descs["m:approvals"] = _t(lang, "d:approvals", n=n)
    if len(ids) > 10 and "m:holidays" in ids:                   # a WhatsApp list has 10 rows; "holidays" still works typed
        ids.remove("m:holidays")
    s.step = None
    return _offer(s, _opts(lang, _t(lang, "menu", name=(emp.name or "").split(" ")[0]), ids, descs=descs))


def _money(v, cur: str) -> str:
    return f"{cur} {float(v or 0):,.2f}"


def _fmt(d: date) -> str:
    return f"{d.day} {month_abbr[d.month]} {d.year}"


def _range(a: date, b: date) -> str:
    return _fmt(a) if a == b else f"{_fmt(a)} – {_fmt(b)}"


def _today(db: Session, emp: Employee) -> date:
    from app.services import location_service
    return location_service.now_in(location_service.timezone_for(db, emp)).date()


# ─────────────────────────────────────────────────────────────── the features

def _feature(db: Session, emp: Employee, s: WaSession, cfg: dict, f: str, text: str) -> list[dict]:
    lang = _lang(emp)
    if f not in FEATURES or f in NOT_IN_MENU and f != "approvals" or not cfg["features"].get(f):
        return [_text(_t(lang, "off"))]
    from app.services.audit_service import log_action
    if _test_chat() and f == "payslip":                  # HR's test chat never shows someone's pay
        return [_text(_t(lang, "test_no_pay"))]
    if not _test_chat():                                  # never an audit row in someone else's name
        log_action(db, "whatsapp_selfservice", emp.id, {"feature": f}, resource_type="whatsapp")
    return globals()[f"_f_{f}"](db, emp, s, lang, text)


def _f_payslip(db, emp, s, lang, text):
    from app.models.payroll import PayrollRecord
    from app.services import org_scope, payslip_pdf
    q = db.query(PayrollRecord).filter(PayrollRecord.employee_id == emp.id, PayrollRecord.status == "final")
    month, year = None, None
    for w in re.findall(r"[a-zA-Z]+|\d+", text.lower()):
        if w in MONTHS:
            month = MONTHS[w]
        elif w.isdigit() and len(w) == 4:
            year = int(w)
        elif w.isdigit() and 1 <= int(w) <= 12 and month is None:
            month = int(w)
    if month:
        q = q.filter(PayrollRecord.month == month)
    if year:
        q = q.filter(PayrollRecord.year == year)
    rec = q.order_by(PayrollRecord.year.desc(), PayrollRecord.month.desc()).first()
    if rec is None:
        return [_text(_t(lang, "no_payslip_month", month=_t(lang, f"month:{month}")) if month else _t(lang, "no_payslip"))]
    ent = org_scope.entity_of(db, emp)
    cur = (ent.currency if ent and getattr(ent, "currency", None) else "INR")
    label = f"{_t(lang, f'month:{rec.month}')} {rec.year}"
    pdf = payslip_pdf.render(rec, emp, ent, lang)
    name = f"Payslip_{emp.employee_code or emp.id}_{rec.year}_{rec.month:02d}.pdf"
    return [{"kind": "document", "pdf": pdf, "filename": name, "record_id": rec.id,
             "text": _t(lang, "payslip", month=label, net=_money(rec.net_salary, cur)),
             "fallback": _t(lang, "payslip_link", month=label, net=_money(rec.net_salary, cur))}]


def _lt_name(db, lang: str, code: str) -> str:
    """38 D: a leave type's name in the person's language: HR's own name there, else the app's word, else English."""
    from app.services import leave_types
    lt = leave_types.get(db, code)
    if lt is not None and (lt.names or {}).get(lang):
        return lt.names[lang]
    if "lt:" + code in T.get(lang, {}) or "lt:" + code in T["en"]:
        return _t(lang, "lt:" + code)
    return lt.name(lang) if lt is not None else code.replace("_", " ")


def _wa_types(db, emp) -> list:
    """38 D: the day leave types this person can ask for here (not short leave, work from home or comp-off)."""
    from app.services import leave_types
    return [t for t in leave_types.available(db, emp) if t.kind in ("yearly", "per_event", "none")]


def _event_day(text: str, today: date) -> date | None:
    """One date for the event (a death or marriage is past, a delivery may be ahead)."""
    got = parse_dates(text or "", today)
    if not got or got[0] != got[1]:
        return None
    d = got[0]
    if (d - today).days > 300:
        try:
            d = d.replace(year=d.year - 1)
        except ValueError:
            return None
    return d


def _f_balance(db, emp, s, lang, text):
    from app.routers.leaves import _get_or_create_balance
    from app.services import leave_policy
    today = _today(db, emp)
    lines = [_t(lang, "balance", year=today.year)]
    for lt in (t.code for t in _wa_types(db, emp) if t.yearly):
        b = _get_or_create_balance(db, emp.id, lt, today.year)
        lines.append(f"• {_lt_name(db, lang, lt)}: {max(0.0, b.total_days - (b.used_days or 0)):g} / {b.total_days:g}")
    co = leave_policy.comp_off_balance(db, emp.id, today)
    if co["total_days"]:
        lines.append(f"• {_t(lang, 'comp_off')}: {co['remaining_days']:g}")
    db.commit()
    return [_text("\n".join(lines))]


def _f_apply(db, emp, s, lang, text):
    from app.services import leave_policy, leave_types
    ids = [f"lt:{t.code}" for t in _wa_types(db, emp)]
    co = leave_types.get(db, "comp_off")
    if (co is None or co.active) and leave_policy.comp_off_available(db, emp.id, _today(db, emp)) > 0:
        ids.append("lt:comp_off")
    ids = ids[:10]                                          # a WhatsApp list has 10 rows
    _set(s, "leave_type")
    return [_offer(s, _opts(lang, _t(lang, "lt"), ids, {i: _lt_name(db, lang, i[3:])[:20] for i in ids}))]


def _f_myleaves(db, emp, s, lang, text):
    from app.models.leave import LeaveRequest
    rows = (db.query(LeaveRequest).filter(LeaveRequest.employee_id == emp.id)
            .order_by(LeaveRequest.created_at.desc() if hasattr(LeaveRequest, "created_at") else LeaveRequest.id.desc())
            .limit(5).all())
    if not rows:
        return [_text(_t(lang, "no_leaves"))]
    lines = [_t(lang, "myleaves")] + [
        f"• {_lt_name(db, lang, r.leave_type)}: {_range(r.start_date, r.end_date)}"
        f" — {_t(lang, 'status:' + r.status)}" for r in rows]
    return [_text("\n".join(lines))]


def _f_attendance(db, emp, s, lang, text):
    from app.models.attendance import AttendanceLog
    today = _today(db, emp)
    log = db.query(AttendanceLog).filter(AttendanceLog.employee_id == emp.id, AttendanceLog.date == today).first()
    if log and log.login_time:
        lines = [_t(lang, "att_today", inn=f"{log.login_time:%H:%M}",
                    out=f"{log.logout_time:%H:%M}" if log.logout_time else "—")]
    else:
        lines = [_t(lang, "att_none")]
    rows = db.query(AttendanceLog).filter(AttendanceLog.employee_id == emp.id,
                                          AttendanceLog.date >= today.replace(day=1), AttendanceLog.date <= today).all()
    present = [r for r in rows if r.login_time]
    lines.append(_t(lang, "att_month", month=_t(lang, f"month:{today.month}"), p=len(present),
                    l=sum(1 for r in present if r.is_late), h=sum(1 for r in present if r.is_half_day)))
    return [_text("\n".join(lines))]


def _f_holidays(db, emp, s, lang, text):
    from app.models.holiday import Holiday
    from app.services import attendance_status
    today = _today(db, emp)
    site = attendance_status.site_of(db, emp)                # no own site: the default one
    q = db.query(Holiday).filter(Holiday.date >= today)
    q = q.filter((Holiday.location_id.is_(None)) | (Holiday.location_id == site)) if site \
        else q.filter(Holiday.location_id.is_(None))
    rows = q.order_by(Holiday.date).limit(5).all()
    if not rows:
        return [_text(_t(lang, "no_holidays"))]
    return [_text("\n".join([_t(lang, "holidays")] + [f"• {_fmt(h.date)}: {h.name}" for h in rows]))]


def _f_claims(db, emp, s, lang, text):
    from app.models.advance import SalaryAdvance
    from app.models.expense import ExpenseClaim
    claims = (db.query(ExpenseClaim).filter(ExpenseClaim.employee_id == emp.id, ExpenseClaim.status != "draft")
              .order_by(ExpenseClaim.id.desc()).limit(5).all())
    advs = db.query(SalaryAdvance).filter(SalaryAdvance.employee_id == emp.id).order_by(SalaryAdvance.id.desc()).limit(5).all()
    if not claims and not advs:
        return [_text(_t(lang, "no_claims"))]
    lines = [_t(lang, "claims")]
    lines += [f"• {c.title}: {_money(c.approved_total if c.approved_total is not None else c.total, c.currency)}"
              f" — {c.status.replace('_', ' ')}" for c in claims]
    lines += [f"• {_t(lang, 'advance')} {messaging.local_months(month_abbr[a.month], lang)} {a.year}: {_money(a.approved_amount or a.amount, a.currency)}"
              f" — {a.status}" for a in advs]
    return [_text("\n".join(lines))]


def _f_help(db, emp, s, lang, text):
    _set(s, "help_text")
    return [_text(_t(lang, "help_ask"))]


def _approval_rows(db, emp, lang) -> list[tuple[str, str, str]]:
    """(option id, title, description) of what waits for this person: leave, gate passes (roadmap 33) and
    visitors at the gate for them. At most 10 (a WhatsApp list)."""
    from app.services import gate
    rows = []
    for r in _pending_for(db, emp):
        who = db.get(Employee, r.employee_id)
        rows.append((f"ap:{r.id}", (who.name if who else "?")[:24],
                     f"{_lt_name(db, lang, r.leave_type)}, "
                     f"{_range(r.start_date, r.end_date)}"[:72]))
    a = gate.approvals_for(db, emp)
    for v in a["visitors"]:
        rows.insert(0, (f"va:{v.id}", v.name[:24], f"{_t(lang, 'vd:allow')}? {v.company or ''} {v.purpose or ''}"[:72]))
    for p in a["passes"]:
        rows.append((f"ga:{p.id}", (p.employee.name if p.employee else "?")[:24],
                     f"{_t(lang, 'm:gatepass')}: {_t(lang, 'gk:' + p.kind)}, {_fmt(p.day)} "
                     f"{p.out_time:%H:%M}-{p.back_time:%H:%M}"[:72]))
    return rows[:10]


def _f_approvals(db, emp, s, lang, text):
    rows = _approval_rows(db, emp, lang)
    if not rows:
        return [_text(_t(lang, "no_approvals"))]
    titles = {i: t for i, t, _ in rows}
    descs = {i: d for i, _, d in rows}
    _set(s, "approvals")
    return [_offer(s, _opts(lang, _t(lang, "approvals"), list(titles), titles, descs))]


def _f_training(db, emp, s, lang, text):
    from app.services import learning                          # 34 J: courses due, with links
    return [_text(learning.wa_text(db, emp, lang))]


def _f_gatepass(db, emp, s, lang, text):
    _set(s, "gate_kind")
    return [_offer(s, _opts(lang, _t(lang, "gate_kind"), ["gk:personal", "gk:official", "gk:medical"]))]


def parse_times(text: str):
    """"14:00-16:00", "2-4 pm", "14.30 से 16" -> (time, time) or None."""
    from datetime import time as dtime
    t = (text or "").translate(_DIGITS).lower().replace("से", "-").replace("to", "-").replace("–", "-")
    t = t.replace("الى", "-").replace("إلى", "-")
    pm = "pm" in t
    m = re.fullmatch(r"\s*(\d{1,2})(?:[:.](\d{2}))?\s*(?:am|pm)?\s*-\s*(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?\s*", t)
    if not m:
        return None
    h1, m1, h2, m2 = int(m.group(1)), int(m.group(2) or 0), int(m.group(3)), int(m.group(4) or 0)
    if pm:
        h1, h2 = (h1 + 12 if h1 < 12 else h1), (h2 + 12 if h2 < 12 else h2)
    try:
        return dtime(h1, m1), dtime(h2, m2)
    except ValueError:
        return None


# ─────────────────────────────────────────────────────────────── the steps

def parse_dates(text: str, today: date) -> tuple[date, date] | None:
    t = text.lower().strip()
    if t in ("today", "aaj", "आज", "اليوم") or t in WORDS["today"]:
        return today, today
    if t in ("tomorrow", "kal", "कल", "غدا", "غدًا") or t in WORDS["tomorrow"]:
        d = today + timedelta(days=1)
        return d, d
    if t in ("parso", "परसों", "day after tomorrow"):
        d = today + timedelta(days=2)
        return d, d
    m = re.fullmatch(r"(\d{1,2})(?:\s*(?:-|to|से|–)\s*(\d{1,2}))?\s*[ /.-]?\s*([a-z]+|\d{1,2})(?:\s*[ /.-]\s*(\d{4}))?", t)
    if not m:
        return None
    d1, d2, mon, yr = m.groups()
    month = MONTHS.get(mon) if not mon.isdigit() else int(mon)
    if not month or not 1 <= month <= 12:
        return None
    year = int(yr) if yr else today.year
    try:
        a = date(year, month, int(d1))
        b = date(year, month, int(d2)) if d2 else a
    except ValueError:
        return None
    if not yr and a < today:                       # "5 Jan" in December: next year
        try:
            a, b = a.replace(year=year + 1), b.replace(year=year + 1)
        except ValueError:
            return None
    return (a, b) if b >= a else None


_ACTIONS = {"leave_confirm": ("cf:yes",), "approval": ("ad:approve", "ad:reject"), "gate_approval": ("gd:approve", "gd:reject"),
            "visitor_answer": ("vd:allow", "vd:no"), "file_what": ("f:bill", "f:hr"), "bill_line": None,
            "doc_number": None, "doc_expiry": None, "help_text": None, "reject_reason": None, "gate_reason": None}


def _is_action(step: str | None, opt: str | None, text: str) -> bool:
    """This answer would approve, apply, save a file or raise a ticket."""
    if step not in _ACTIONS:
        return False
    opts = _ACTIONS[step]
    return opt in opts if opts else bool(opt or text)


def _step(db: Session, emp: Employee, s: WaSession, cfg: dict, opt: str | None, text: str) -> list[dict]:
    lang = _lang(emp)
    d = dict(s.data or {})
    step = s.step
    if _test_chat() and _is_action(step, opt, text):
        wa_media.drop(d.get("file"))
        _reset(s)
        return [_text(_t(lang, "test_only"))]
    if step in FILE_STEPS:
        got = _file_step(db, emp, s, cfg, lang, d, step, opt, text)
        if got is not None:
            return got
    if step == "leave_type" and opt and opt.startswith("lt:"):
        from app.services import leave_types
        lt = leave_types.get(db, opt[3:])
        if lt is not None and lt.event:                    # 38 D: maternity, bereavement ... name the day first
            _set(s, "leave_event", kind=opt[3:])
            return [_text(_t(lang, "ev:" + lt.event))]
        _set(s, "leave_dates", kind=opt[3:])
        return [_text(_t(lang, "dates"))]
    if step == "leave_event":
        got = _event_day(text, _today(db, emp))
        if not got:
            return [_text(_t(lang, "bad_event"))]
        _set(s, "leave_dates", event=got.isoformat())
        return [_text(_t(lang, "dates"))]
    if step == "leave_dates":
        from app.services import leave_types
        got = parse_dates(text, _today(db, emp))
        if not got:
            return [_text(_t(lang, "bad_dates"))]
        lt = leave_types.get(db, d.get("kind"))
        one = got[0] == got[1] and (lt is None or lt.half_day_allowed)
        _set(s, "leave_half" if one else "leave_reason", start=got[0].isoformat(), end=got[1].isoformat())
        if one:
            return [_offer(s, _opts(lang, _t(lang, "half"), ["hd:full", "hd:first", "hd:second"]))]
        return [_offer(s, _opts(lang, _t(lang, "reason"), ["rs:skip"]))]
    if step == "leave_half" and opt and opt.startswith("hd:"):
        _set(s, "leave_reason", half=None if opt == "hd:full" else opt[3:])
        return [_offer(s, _opts(lang, _t(lang, "reason"), ["rs:skip"]))]
    if step == "leave_reason":
        _set(s, "leave_confirm", reason=None if opt == "rs:skip" else (text[:500] or None))
        d = s.data
        half = _t(lang, f"{d['half']}_half") if d.get("half") else ""
        return [_offer(s, _opts(lang, _t(lang, "confirm", kind=_lt_name(db, lang, d["kind"]), half=half,
                                      dates=_range(date.fromisoformat(d["start"]), date.fromisoformat(d["end"]))),
                                ["cf:yes", "cf:no"]))]
    if step == "leave_confirm" and opt in ("cf:yes", "cf:no"):
        _reset(s)
        if opt == "cf:no":
            return [_text(_t(lang, "cancelled"))]
        return [_apply_leave(db, emp, lang, d)]
    if step == "help_text" and text and not opt:
        return [_ticket(db, emp, s, lang, text)]
    wa_media.drop(d.get("file"))
    if opt and opt.startswith("ap:"):
        return [_approval_card(db, emp, s, lang, int(opt[3:]))]
    got = _gate_step(db, emp, s, lang, d, step, opt, text)
    if got is not None:
        return got
    if step == "approval" and opt in ("ad:approve", "ad:reject"):
        if opt == "ad:approve":
            _reset(s)
            return [_decide(db, emp, lang, d["leave_id"], True)]
        _set(s, "reject_reason")
        return [_text(_t(lang, "reject_reason"))]
    if step == "reject_reason" and text and not opt:
        _reset(s)
        return [_decide(db, emp, lang, d["leave_id"], False, text[:300])]
    _reset(s)
    return [_text(_t(lang, "not_understood")), menu(db, emp, s, cfg)]


# ─────────────────────────────────────────────────────────────── a photo / file (roadmap 32)

FILE_STEPS = ("file_what", "doc_kind", "doc_number", "doc_expiry", "bill_line")
NEEDS_EXPIRY = ("passport", "driving_licence", "visa", "residence_id", "work_permit", "labour_card")
_DIGITS = DIGITS


def _in_body(text: str, option_id: str | None, media: dict | None) -> str:
    if media is None:
        return text or f"[{option_id}]"
    tag = f"[{media['unsupported']}]" if media.get("unsupported") else "[file]"
    return f"{tag} {text}".strip()


def parse_day(text: str) -> date | None:
    t = re.sub(r"\s+", " ", (text or "").translate(_DIGITS).strip())
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%b %d %Y",
                "%d-%m-%y", "%d/%m/%y"):
        try:
            return datetime.strptime(t.replace(",", ""), fmt).date()
        except ValueError:
            continue
    return None


def _file_in(db: Session, emp: Employee, s: WaSession, cfg: dict, media: dict, caption: str) -> list[dict]:
    """A photo / file from an employee: kept (encrypted) and the question what it is for."""
    lang = _lang(emp)
    if not cfg["features"].get("files"):
        return [_text(_t(lang, "file_off"))]
    try:
        got = wa_media.fetch(db, media)
    except wa_media.MediaError as err:
        return [_text(_t(lang, err.key))]
    if s.step == "help_text" and cfg["features"].get("help"):       # "Talk to HR", then a photo: in the ticket
        if _test_chat():
            _reset(s)
            return [_text(_t(lang, "test_only"))]
        note = caption if len(caption or "") >= 5 else _t(lang, "file_note")
        return [_ticket(db, emp, s, lang, note, files=[(got.name, got.data)])]
    wa_media.drop((s.data or {}).get("file"))
    held = wa_media.hold(got)
    _reset(s)
    _set(s, "file_what", file=held, caption=(caption or "")[:500])
    ids = ["f:doc"] + (["f:bill"] if cfg["features"].get("claims") else []) + \
        (["f:hr"] if cfg["features"].get("help") else []) + ["f:cancel"]
    what = _t(lang, "photo" if got.mime.startswith("image/") else "document")
    return [_offer(s, _opts(lang, _t(lang, "file_what", what=what), ids))]


def _bill_lines(db: Session, emp: Employee) -> list:
    from app.models.expense import ExpenseClaim, ExpenseLine
    return (db.query(ExpenseLine).join(ExpenseClaim, ExpenseLine.claim_id == ExpenseClaim.id)
            .filter(ExpenseClaim.employee_id == emp.id, ExpenseClaim.status == "draft",
                    ExpenseLine.receipt_stored.is_(None), ExpenseLine.category != "mileage")
            .order_by(ExpenseLine.date.desc(), ExpenseLine.id.desc()).limit(9).all())


def _line_label(ln) -> str:
    return f"{ln.date:%d %b} · {str(ln.category).replace('_', ' ').capitalize()}"


def _done(s: WaSession, held: dict | None, reply: dict) -> list[dict]:
    wa_media.drop(held)
    _reset(s)
    return [reply]


def _save_doc(db: Session, emp: Employee, s: WaSession, lang: str, d: dict, expiry: date | None) -> list[dict]:
    from app.services import vault
    held = d.get("file") or {}
    try:
        vault.add_mine(db, emp, {"kind": d["kind"], "number": d.get("number"),
                                 "expiry_date": expiry.isoformat() if expiry else None},
                       held.get("name") or "document", wa_media.take(held))
    except HTTPException as err:
        db.rollback()
        if expiry and isinstance(err.detail, list) and any(x.get("loc", [None])[-1] == "expiry_date" for x in err.detail):
            return [_text(_t(lang, "error", msg=_words(err, lang)) + "\n" + _t(lang, "doc_expiry"))]  # the file is kept
        return _done(s, held, _text(_t(lang, "error", msg=_words(err, lang))))
    except OSError:
        return _done(s, held, _text(_t(lang, "file_failed")))
    return _done(s, held, _text(_t(lang, "doc_saved", kind=_t(lang, "dk:" + d["kind"]))))


def _file_step(db: Session, emp: Employee, s: WaSession, cfg: dict, lang: str, d: dict, step: str,
               opt: str | None, text: str) -> list[dict] | None:
    held = d.get("file")
    if not held:
        return None
    if step == "file_what" and opt == "f:cancel":
        return _done(s, held, _text(_t(lang, "file_dropped")))
    if step == "file_what" and opt == "f:doc":
        _set(s, "doc_kind")
        descs = {f"dk:{k}": _t(lang, f"dd:{k}") for k in DOC_KINDS if _t(lang, f"dd:{k}") != f"dd:{k}"}
        return [_offer(s, _opts(lang, _t(lang, "doc_kind"), [f"dk:{k}" for k in DOC_KINDS], descs=descs))]
    if step == "file_what" and opt == "f:bill" and cfg["features"].get("claims"):
        lines = _bill_lines(db, emp)
        if not lines:                                   # 34 A: nothing to attach it to: read it as a new bill
            return _scan_bill(db, emp, s, lang, held)
        _set(s, "bill_line")
        return [_offer(s, _opts(lang, _t(lang, "bill_pick"), ["bl:new"] + [f"bl:{ln.id}" for ln in lines],
                                titles={f"bl:{ln.id}": _line_label(ln) for ln in lines},
                                descs={"bl:new": _t(lang, "bd:new"),
                                       **{f"bl:{ln.id}": f"{_money(ln.amount, ln.currency)} · {ln.description}"[:72]
                                          for ln in lines}}))]
    if step == "bill_line" and opt == "bl:new" and cfg["features"].get("claims"):
        return _scan_bill(db, emp, s, lang, held)
    if step == "file_what" and opt == "f:hr" and cfg["features"].get("help"):
        from app.models.helpdesk import HelpTicket
        from app.services import helpdesk
        t = (db.query(HelpTicket).filter(HelpTicket.employee_id == emp.id,
                                         HelpTicket.status.in_(("open", "in_progress", "waiting")))
             .order_by(HelpTicket.id.desc()).first())
        if t is None:
            _set(s, "help_text")
            return [_text(_t(lang, "help_file"))]
        cap = d.get("caption") or ""
        try:
            helpdesk.reply(db, emp, t, cap if len(cap) >= 2 else _t(lang, "file_note"),
                           files=[(held["name"], wa_media.take(held))])
        except HTTPException as err:
            db.rollback()
            return _done(s, held, _text(_t(lang, "error", msg=_words(err, lang))))
        return _done(s, held, _text(_t(lang, "hr_attached", id=t.id)))
    if step == "doc_kind" and opt and opt.startswith("dk:") and opt[3:] in DOC_KINDS:
        _set(s, "doc_number", kind=opt[3:])
        return [_offer(s, _opts(lang, _t(lang, "doc_number"), ["dn:skip"]))]
    if step == "doc_number" and (opt == "dn:skip" or text):
        number = None if opt == "dn:skip" else re.sub(r"\s+", " ", text.translate(_DIGITS)).strip()[:60] or None
        if number and not any(ch.isalnum() for ch in number):     # "-" or ".": no number, as a skip
            number = None
        if d.get("kind") in NEEDS_EXPIRY:
            _set(s, "doc_expiry", number=number)
            s.data = {k: v for k, v in s.data.items() if k != "opts"}
            return [_text(_t(lang, "doc_expiry"))]
        return _save_doc(db, emp, s, lang, {**d, "number": number}, None)
    if step == "doc_expiry" and text:
        day = parse_day(text)
        if day is None:
            return [_text(_t(lang, "bad_date"))]
        return _save_doc(db, emp, s, lang, d, day)
    if step == "bill_line" and opt and opt.startswith("bl:"):
        from app.models.expense import ExpenseClaim, ExpenseLine
        from app.services import expenses
        ln = db.get(ExpenseLine, int(opt[3:])) if opt[3:].isdigit() else None
        claim = db.get(ExpenseClaim, ln.claim_id) if ln is not None else None
        if claim is None or claim.employee_id != emp.id:
            return _done(s, held, _text(_t(lang, "not_understood")))
        try:
            expenses.add_receipt(db, claim, ln.id, held["name"], wa_media.take(held))
        except HTTPException as err:
            db.rollback()
            return _done(s, held, _text(_t(lang, "error", msg=_words(err, lang))))
        return _done(s, held, _text(_t(lang, "bill_saved", line=_line_label(ln))))
    return None


def _scan_bill(db: Session, emp: Employee, s: WaSession, lang: str, held: dict) -> list[dict]:
    """34 A: a new expense from the bill; the AI reads it after the commit and the answer comes here."""
    from app.services import bill_ocr
    try:
        claim, _ = bill_ocr.scan(db, emp, held.get("name") or "bill", wa_media.take(held), via="wa:" + s.phone)
    except HTTPException as err:
        db.rollback()
        return _done(s, held, _text(_t(lang, "error", msg=_words(err, lang))))
    except OSError:
        return _done(s, held, _text(_t(lang, "file_failed")))
    return _done(s, held, _text(_t(lang, "bill_reading", claim=claim.title)))


def bill_read(db: Session, ln, phone: str) -> None:
    """34 A: what the AI read on a bill sent here ("₹1,240.00 · Shell · 3 Dec: added to your draft claim")."""
    from app.services import expenses
    claim = ln.claim
    emp = claim.employee
    lang = _lang(emp)
    read = (ln.ocr_fields or {}).get("read") or {}
    if ln.ocr_status != "read":
        return push(db, emp, phone, _t(lang, "bill_unread", claim=claim.title))
    parts = [expenses._money(ln.currency, ln.amount) if ln.amount > 0 else
             (expenses._money(read.get("currency") or ln.currency, read["total"]) if read.get("total") else None),
             ln.merchant, messaging.local_months(f"{ln.date.day} {month_abbr[ln.date.month]}", lang)]
    push(db, emp, phone, _t(lang, "bill_read", what=" · ".join(p for p in parts if p), claim=claim.title))


def push(db: Session, emp: Employee, phone: str, text: str) -> None:
    """A message later on, not an answer to one: in the chat (Meta, the test chat), else as an HR message."""
    lang = _lang(emp)
    provider = messaging.settings_of(db).get("provider")
    if phone.startswith("test-") or provider == "test":
        log_test(db, phone, [_text(text)], emp.id, lang)
    elif provider == "meta":
        send_meta(db, phone, [_text(text)], emp.id, lang)
    else:
        messaging.notify_employee(db, emp, "hr_message", message=text)


def _words(err, lang: str = "en") -> str:
    if isinstance(err, HTTPException):
        det = err.detail
        if isinstance(det, list):
            return "; ".join(str(x.get("msg")) for x in det if isinstance(x, dict))
        return str(det)
    if hasattr(err, "errors"):
        return "; ".join(str(x.get("msg", "")).replace("Value error, ", "") for x in err.errors())
    return _t(lang, "try_again")


def _apply_leave(db: Session, emp: Employee, lang: str, d: dict) -> dict:
    from pydantic import ValidationError

    from app.routers.leaves import request_leave
    from app.schemas.leave import LeaveRequestCreate
    from app.services.audit_service import log_action
    try:
        payload = LeaveRequestCreate(leave_type=d["kind"], start_date=d["start"], end_date=d["end"],
                                     half_day=d.get("half"), reason=d.get("reason"), event_date=d.get("event"))
        req = request_leave(payload=payload, request=None, db=db, current_user=emp)
    except (HTTPException, ValidationError) as err:
        db.rollback()
        return _text(_t(lang, "error", msg=_words(err, lang)))
    log_action(db, "leave_requested_whatsapp", emp.id, {"leave_id": req.id}, resource_type="leave_request",
               resource_id=req.id)
    dates = _range(req.start_date, req.end_date)
    kind = _lt_name(db, lang, req.leave_type)
    if req.is_lop and req.lop_days:
        return _text(_t(lang, "sent_lop", kind=kind, dates=dates, lop=req.lop_days))
    return _text(_t(lang, "sent", kind=kind, dates=dates))


def _ticket(db: Session, emp: Employee, s: WaSession, lang: str, text: str,
            files: list[tuple[str, bytes]] | None = None) -> dict:
    from app.services import helpdesk
    if len(text) < 5:
        return _text(_t(lang, "help_short"))
    held = (s.data or {}).get("file")
    if held and files is None:
        try:
            files = [(held["name"], wa_media.take(held))]
        except OSError:
            files = None
    cats = helpdesk.categories(db, emp)
    cat = next((c for c in cats if c.name.lower() in ("general", "other", "others") and not c.confidential), None) \
        or next((c for c in cats if not c.confidential), None)
    _reset(s)
    try:
        subject = re.sub(r"\s+", " ", text)[:60]
        t = helpdesk.create(db, emp, cat.id if cat else 0, subject if len(subject) >= 3 else "WhatsApp", text,
                            files=files)
    except HTTPException as err:
        db.rollback()
        return _text(_t(lang, "error", msg=_words(err, lang)))
    wa_media.drop(held)
    return _text(_t(lang, "ticket", id=t.id))


def _gate_step(db: Session, emp: Employee, s: WaSession, lang: str, d: dict, step: str | None, opt: str | None,
               text: str) -> list[dict] | None:
    """Roadmap 33 on WhatsApp: ask for a gate pass; a manager decides one; a host answers about a visitor."""
    from app.models.gate import GatePass, Visitor
    from app.services import gate
    if step == "gate_kind" and opt and opt.startswith("gk:"):
        _set(s, "gate_times", kind=opt[3:])
        s.data = {k: v for k, v in s.data.items() if k != "opts"}
        return [_text(_t(lang, "gate_times"))]
    if step == "gate_times" and text and not opt:
        got = parse_times(text)
        if not got:
            return [_text(_t(lang, "bad_times"))]
        _set(s, "gate_reason", out=got[0].strftime("%H:%M"), back=got[1].strftime("%H:%M"))
        return [_offer(s, _opts(lang, _t(lang, "gate_reason"), ["rs:skip"]))]
    if step == "gate_reason" and (opt == "rs:skip" or (text and not opt)):
        _reset(s)
        try:
            p = gate.request_pass(db, emp, {"kind": d["kind"], "out_time": d["out"], "back_time": d["back"],
                                            "reason": None if opt == "rs:skip" else text[:300]}, source="whatsapp")
        except HTTPException as err:
            db.rollback()
            return [_text(_t(lang, "error", msg=_words(err, lang)))]
        msg = _t(lang, "gate_sent", kind=_t(lang, "gk:" + p.kind), times=f"{d['out']}-{d['back']}")
        return [_text(msg + (_t(lang, "gate_over") if p.over_allowance else ""))]
    if opt and opt.startswith("ga:") and opt[3:].isdigit():
        p = db.get(GatePass, int(opt[3:]))
        if p is None or p.status != "pending" or p.employee is None or not gate.may_approve(db, emp, p.employee):
            _reset(s)
            return [_text(_t(lang, "gone"))]
        _set(s, "gate_approval", pass_id=p.id)
        return [_offer(s, _opts(lang, _t(lang, "gate_card", who=p.employee.name, kind=_t(lang, "gk:" + p.kind),
                                         day=_fmt(p.day), times=f"{p.out_time:%H:%M}-{p.back_time:%H:%M}",
                                         reason=p.reason or ""), ["gd:approve", "gd:reject"]))]
    if step == "gate_approval" and opt in ("gd:approve", "gd:reject"):
        _reset(s)
        p = db.get(GatePass, d.get("pass_id") or 0)
        if p is None:
            return [_text(_t(lang, "gone"))]
        try:
            gate.decide_pass(db, emp, p, opt == "gd:approve")
        except HTTPException as err:
            db.rollback()
            return [_text(_t(lang, "gone") if err.status_code == 409 else _t(lang, "error", msg=_words(err, lang)))]
        return [_text(_t(lang, "gate_ok" if opt == "gd:approve" else "gate_no", who=p.employee.name))]
    if opt and opt.startswith("va:") and opt[3:].isdigit():
        v = db.get(Visitor, int(opt[3:]))
        if v is None or v.status != "waiting" or v.host_id != emp.id:
            _reset(s)
            return [_text(_t(lang, "gone"))]
        _set(s, "visitor_answer", visitor_id=v.id)
        who = v.name + (f" ({v.company})" if v.company else "")
        return [_offer(s, _opts(lang, _t(lang, "visitor_card", who=who, purpose=v.purpose or ""), ["vd:allow", "vd:no"]))]
    if step == "visitor_answer" and opt in ("vd:allow", "vd:no"):
        _reset(s)
        v = db.get(Visitor, d.get("visitor_id") or 0)
        if v is None:
            return [_text(_t(lang, "gone"))]
        try:
            gate.host_decide(db, emp, v, opt == "vd:allow")
        except HTTPException:
            db.rollback()
            return [_text(_t(lang, "gone"))]
        return [_text(_t(lang, "visitor_ok" if opt == "vd:allow" else "visitor_no", who=v.name))]
    return None


def _approval_card(db: Session, emp: Employee, s: WaSession, lang: str, leave_id: int) -> dict:
    from app.models.leave import LeaveRequest
    r = db.get(LeaveRequest, leave_id)
    if r is None or r not in _pending_for(db, emp):
        _reset(s)
        return _text(_t(lang, "no_approvals"))
    who = db.get(Employee, r.employee_id)
    _set(s, "approval", leave_id=r.id)
    half = _t(lang, f"{r.half_day}_half") if r.half_day else ""
    return _offer(s, _opts(lang, _t(lang, "ad", who=who.name if who else "?", kind=_lt_name(db, lang, r.leave_type),
                                    dates=_range(r.start_date, r.end_date) + half, reason=r.reason or ""),
                           ["ad:approve", "ad:reject"]))


def _decide(db: Session, emp: Employee, lang: str, leave_id: int, approve: bool, reason: str | None = None) -> dict:
    from app.models.leave import LeaveRequest
    from app.routers.leaves import approve_leave, reject_leave
    from app.schemas.leave import DecisionIn
    from app.services.audit_service import log_action
    r = db.get(LeaveRequest, leave_id)
    if r is None or r not in _pending_for(db, emp):
        return _text(_t(lang, "no_approvals"))
    who = db.get(Employee, r.employee_id)
    dates = _range(r.start_date, r.end_date)
    try:
        if approve:
            out = approve_leave(leave_id=r.id, request=None, db=db, current_user=emp)
        else:
            out = reject_leave(leave_id=r.id, request=None, payload=DecisionIn(note=reason), db=db, current_user=emp)
    except HTTPException as err:
        db.rollback()
        return _text(_t(lang, "error", msg=_words(err, lang)))
    log_action(db, "leave_decided_whatsapp", emp.id, {"leave_id": r.id, "approved": approve},
               resource_type="leave_request", resource_id=r.id)
    name = who.name if who else "?"
    if approve and getattr(out, "status", None) == "pending_hr":
        return _text(_t(lang, "pending_hr", who=name))
    return _text(_t(lang, "approved" if approve else "rejected", who=name, dates=dates))


# ─────────────────────────────────────────────────────────────── sending the replies

def _log_out(db: Session, emp_id: int | None, to: str, lang: str, body: str, provider: str, status: str,
             pid: str | None = None, error: str | None = None) -> MessageLog:
    m = MessageLog(employee_id=emp_id, channel="whatsapp", to=to[:20], event="selfservice_reply", language=lang,
                   body=body, status=status, provider=provider[:10], provider_id=pid, error=(error or None) and error[:300],
                   direction="out", sent_at=datetime.utcnow())
    db.add(m)
    db.commit()
    return m


def as_text(reply: dict, lang: str = "en") -> str:
    """A reply as plain text: the options numbered (Twilio, SMS, the log)."""
    s = reply.get("text") or ""
    if reply["kind"] == "options":
        s += "\n" + _t(lang, "reply_number") + "\n" + "\n".join(
            f"{i}. {o[1]}" + (f" ({o[2]})" if o[2] else "") for i, o in enumerate(reply["options"], 1))
    elif reply["kind"] == "document":
        s = f"{s}\n[{reply['filename']}]"
    return s


def meta_body(to: str, reply: dict, lang: str = "en") -> dict:
    """The Cloud API message for one reply (not a document): text, up to 3 reply buttons, or a list (10 rows)."""
    base = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to.lstrip("+")}
    if reply["kind"] == "text":
        return {**base, "type": "text", "text": {"body": reply["text"][:4096]}}
    opts = reply["options"]
    if len(opts) <= 3 and not any(o[2] for o in opts):
        return {**base, "type": "interactive", "interactive": {
            "type": "button", "body": {"text": reply["text"][:1024]},
            "action": {"buttons": [{"type": "reply", "reply": {"id": o[0][:256], "title": o[1][:20]}} for o in opts]}}}
    if len(opts) > 10:
        return {**base, "type": "text", "text": {"body": as_text(reply, lang)[:4096]}}
    return {**base, "type": "interactive", "interactive": {
        "type": "list", "body": {"text": reply["text"][:4096]},
        "action": {"button": (reply.get("button") or "Menu")[:20], "sections": [{"title": (reply.get("button") or "Menu")[:24], "rows": [
            {"id": o[0][:200], "title": o[1][:24], **({"description": o[2][:72]} if o[2] else {})} for o in opts]}]}}}


def send_meta(db: Session, to: str, replies: list[dict], emp_id: int | None = None, lang: str = "en",
              client=None) -> None:
    cfg = messaging.settings_of(db)
    token, pid = messaging._secret(db, messaging.META_TOKEN), cfg["meta"].get("phone_number_id")
    from app.core.config import settings as app_settings
    base = f"{app_settings.META_GRAPH_URL.rstrip('/')}/{cfg['meta'].get('api_version') or 'v26.0'}"
    http = client or httpx
    for r in replies:
        try:
            if not token or not pid:
                raise RuntimeError("The WhatsApp Cloud API token or phone number id is not set")
            head = {"Authorization": f"Bearer {token}"}
            media = None
            if r["kind"] == "document":
                up = http.post(f"{base}/{pid}/media", headers=head, timeout=TIMEOUT,
                               data={"messaging_product": "whatsapp", "type": "application/pdf"},
                               files={"file": (r["filename"], r["pdf"], "application/pdf")})
                if up.status_code >= 400:
                    raise RuntimeError(f"Meta media {up.status_code}: {up.text[:200]}")
                media = up.json().get("id")
                body = {"messaging_product": "whatsapp", "to": to.lstrip("+"), "type": "document",
                        "document": {"id": media, "filename": r["filename"], "caption": r["text"][:1024]}}
            else:
                body = meta_body(to, r, lang)
            res = http.post(f"{base}/{pid}/messages", headers=head, json=body, timeout=TIMEOUT)
            data = res.json() if res.content else {}
            if media:
                try:
                    http.delete(f"{base}/{media}", headers=head, timeout=TIMEOUT)
                except Exception:  # noqa: BLE001
                    pass
            if res.status_code >= 400:
                err = data.get("error") or {}
                raise RuntimeError(f"Meta {err.get('code') or res.status_code}: {err.get('message') or 'HTTP error'}")
            _log_out(db, emp_id, to, lang, as_text(r, lang), "meta", "sent",
                     ((data.get("messages") or [{}])[0]).get("id"))
        except Exception as err:  # noqa: BLE001
            db.rollback()
            _log_out(db, emp_id, to, lang, as_text(r, lang), "meta", "failed", error=str(err))


def send_meta_later(to: str, replies: list[dict], emp_id: int | None, lang: str) -> None:
    def run():
        from app.core.database import SessionLocal
        db = SessionLocal()
        try:
            send_meta(db, to, replies, emp_id, lang)
        finally:
            db.close()
    threading.Thread(target=run, daemon=True).start()


def file_link(db: Session, phone: str, record_id: int) -> str | None:
    """A one-time link (15 minutes) to the payslip PDF, for Twilio's MediaUrl; None without the public address."""
    from app.core.config import settings as app_settings
    if not app_settings.PUBLIC_APP_URL:
        return None
    s = db.query(WaSession).filter(WaSession.phone == phone[:20]).first()
    if s is None:
        return None
    token = secrets.token_urlsafe(24)
    s.data = {**(s.data or {}), "file": {"h": hashlib.sha256(token.encode()).hexdigest(), "rid": record_id,
                                         "exp": (datetime.utcnow() + timedelta(minutes=15)).isoformat()}}
    db.commit()
    return f"{app_settings.PUBLIC_APP_URL.rstrip('/')}/api/messaging/whatsapp/file/{token}"


def open_file(db: Session, token: str) -> tuple[bytes, str] | None:
    from app.models.payroll import PayrollRecord
    from app.services import org_scope, payslip_pdf
    h = hashlib.sha256((token or "").encode()).hexdigest()
    for s in db.query(WaSession).filter(WaSession.employee_id.isnot(None)):
        f = (s.data or {}).get("file") or {}
        if f.get("h") and hmac.compare_digest(f["h"], h):
            s.data = {k: v for k, v in s.data.items() if k != "file"}      # once
            db.commit()
            if datetime.fromisoformat(f["exp"]) < datetime.utcnow():
                return None
            rec, emp = db.get(PayrollRecord, f["rid"]), db.get(Employee, s.employee_id)
            if rec is None or emp is None or rec.employee_id != emp.id or rec.status != "final":
                return None
            return (payslip_pdf.render(rec, emp, org_scope.entity_of(db, emp), _lang(emp)),
                    f"Payslip_{rec.year}_{rec.month:02d}.pdf")
    return None


def twiml(db: Session, phone: str, replies: list[dict], emp_id: int | None, lang: str) -> str:
    from xml.sax.saxutils import escape
    parts = []
    for r in replies:
        media = ""
        text = as_text(r, lang)
        if r["kind"] == "document":
            url = file_link(db, phone, r["record_id"])
            text = r["text"] if url else r["fallback"]
            media = f"<Media>{escape(url)}</Media>" if url else ""
        parts.append(f"<Message><Body>{escape(text[:1600])}</Body>{media}</Message>")
        _log_out(db, emp_id, phone, lang, text, "twilio", "sent")
    return "<?xml version=\"1.0\" encoding=\"UTF-8\"?><Response>" + "".join(parts) + "</Response>"


def log_test(db: Session, phone: str, replies: list[dict], emp_id: int | None, lang: str) -> None:
    for r in replies:
        _log_out(db, emp_id, phone, lang, as_text(r, lang), "test", "test")


STATUS_RANK = {"queued": 0, "sent": 1, "delivered": 2, "read": 3}      # §75: Meta's statuses come out of order


def statuses(db: Session, stats: list[dict]) -> None:
    """Meta's delivery statuses: a failed message is marked failed (with its reason); §75: delivered and read are kept
    too, never going back, and a message already delivered is not marked failed."""
    for st in stats:
        if st.get("status") == "failed" and st.get("id"):
            m = db.query(MessageLog).filter(MessageLog.provider_id == st["id"], MessageLog.direction == "out").first()
            if m is not None and m.status not in ("delivered", "read"):
                m.status, m.error = "failed", (st.get("error") or "failed")[:300]
        elif st.get("status") in ("delivered", "read") and st.get("id"):
            m = db.query(MessageLog).filter(MessageLog.provider_id == st["id"], MessageLog.direction == "out").first()
            if m is not None and STATUS_RANK.get(st["status"], 0) > STATUS_RANK.get(m.status, 9):
                m.status = st["status"]
    db.commit()


# ─────────────────────────────────────────────────────────────── retention

def blank_old(db: Session, today: datetime | None = None) -> int:
    days = int(settings_of(db)["keep_days"])
    cut = (today or datetime.utcnow()) - timedelta(days=days)
    n = 0
    for m in db.query(MessageLog).filter(MessageLog.direction == "in", MessageLog.created_at < cut,
                                         MessageLog.body != "—"):
        m.body = "—"
        n += 1
    db.query(WaSession).filter(WaSession.updated_at < cut).delete()
    db.commit()
    wa_media.clean_inbox()
    return n
