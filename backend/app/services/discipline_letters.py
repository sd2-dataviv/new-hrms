"""Roadmap 43 B: the letters of a disciplinary case, in English, Hindi or Arabic (a PDF each).

    pdf(db, case, kind, lang, by, extra)   the letter's bytes
    lang_for(emp)                          the person's letter language (en / hi / ar)
"""
from __future__ import annotations

import os
from datetime import date, datetime

from sqlalchemy.orm import Session

from app.models.discipline import DisciplineCase
from app.models.employee import Employee

LANGS = ("en", "hi", "ar")

T = {
    "en": {
        "ref": "Ref", "date": "Date", "to": "To", "for": "For {company}", "hr": "Human Resources",
        "sign": "Please sign for this letter in the HR app, under My Cases.",
        "rule": "the rule: {rule}", "no_rule": "the company's rules of conduct",
        "show_cause": ("Show-Cause Notice",
                       "It is reported that on {incident} {place}: {charges}\n\nThis is a breach of {rule}.\n\n"
                       "You are asked to explain in writing, by {due}, why disciplinary action should not be taken "
                       "against you. You can reply in the HR app (My Cases) or in writing to HR. If no reply is "
                       "received by then, the matter will be decided on the record."),
        "inquiry": ("Notice of Inquiry",
                    "Your reply to the show-cause notice has been considered, and an inquiry will be held into the "
                    "charges.\n\nInquiry officer: {officer}\nFirst hearing: {hearing} {where}\n\nYou may bring a "
                    "co-worker to help you. If you do not attend, the inquiry may go on without you."),
        "suspension": ("Suspension Pending Inquiry",
                       "You are suspended from {start} until the inquiry ends. Do not come to work during the "
                       "suspension; your attendance and gate passes are stopped. You can still sign in to the HR app "
                       "to reply and to see your hearings.\n\n{pay}"),
        "pay_in": ("You will be paid a subsistence allowance: half of your wages for the first 90 days, and three "
                   "quarters after that if the delay is not caused by you."),
        "pay_other": "Your pay during the suspension follows the law and your contract.",
        "suspension_end": ("End of Suspension", "Your suspension ends on {end}. Please report for work on {back}."),
        "penalty": ("Order of Penalty",
                    "The charges, your reply{inquiry} have been considered. The following penalty is given:\n\n"
                    "{penalty}\n\nYou may appeal within {days} days, to {authority}, through the HR app (My Cases)."),
        "with_inquiry": " and the findings of the inquiry",
        "closed": ("Closure of the Matter", "{why}"),
        "why": {"reply_accepted": "Your reply has been accepted. The matter is closed and no action will be taken.",
                "no_case": "The charges were not proved. The matter is closed and no action will be taken.",
                "withdrawn": "The matter is withdrawn and closed. No action will be taken.",
                "counselled": "You were counselled on the matter. It is closed and no penalty is given."},
        "appeal": ("Decision on Your Appeal", "Your appeal has been considered by {authority}.\n\n{result}"),
        "result": {"upheld": "The penalty stands.", "modified": "The penalty is changed to: {penalty}",
                   "set_aside": "The penalty is set aside. The matter is closed."},
        "p": {"oral_warning": "An oral warning, kept on your record until {until}.",
              "written_warning": "A written warning, kept on your record until {until}.",
              "final_warning": "A final warning, kept on your record until {until}. A further breach may lead to "
                               "dismissal.",
              "fine": "A fine of {amount}, taken from your pay for {month}.",
              "suspension": "Suspension without pay for {days} days, from {start} to {end}.",
              "stop_increment": "Your next increment is stopped, until {until}.",
              "stop_promotion": "You will not be considered for promotion until {until}.",
              "termination": "Dismissal from service. Your last working day is {end}."},
        "authority_hr": "the HR Head",
    },
    "hi": {
        "ref": "संदर्भ", "date": "दिनांक", "to": "प्रति", "for": "{company} की ओर से", "hr": "मानव संसाधन विभाग",
        "sign": "कृपया एचआर ऐप में 'मेरे केस' में जाकर इस पत्र की पावती दें।",
        "rule": "नियम: {rule}", "no_rule": "कंपनी के आचरण नियम",
        "show_cause": ("कारण बताओ नोटिस",
                       "सूचना मिली है कि {incident} को {place}: {charges}\n\nयह {rule} का उल्लंघन है।\n\n"
                       "आपसे कहा जाता है कि {due} तक लिखित में बताएं कि आपके विरुद्ध अनुशासनात्मक कार्रवाई क्यों न "
                       "की जाए। आप एचआर ऐप ('मेरे केस') में या एचआर को लिखकर उत्तर दे सकते हैं। तब तक उत्तर न "
                       "मिलने पर मामले का निर्णय उपलब्ध रिकॉर्ड के आधार पर किया जाएगा।"),
        "inquiry": ("जांच की सूचना",
                    "कारण बताओ नोटिस पर आपके उत्तर पर विचार किया गया है, और आरोपों की जांच की जाएगी।\n\n"
                    "जांच अधिकारी: {officer}\nपहली सुनवाई: {hearing} {where}\n\nआप सहायता के लिए किसी सहकर्मी को "
                    "साथ ला सकते हैं। आपके उपस्थित न होने पर जांच आपकी अनुपस्थिति में भी आगे बढ़ सकती है।"),
        "suspension": ("जांच लंबित रहने तक निलंबन",
                       "आपको {start} से जांच पूरी होने तक निलंबित किया जाता है। निलंबन के दौरान काम पर न आएं; "
                       "आपकी हाज़िरी और गेट पास बंद रहेंगे। उत्तर देने और सुनवाई देखने के लिए आप एचआर ऐप में "
                       "साइन इन कर सकते हैं।\n\n{pay}"),
        "pay_in": ("आपको निर्वाह भत्ता मिलेगा: पहले 90 दिन वेतन का आधा, और उसके बाद, यदि देरी आपके कारण न हो, "
                   "तो वेतन का तीन-चौथाई।"),
        "pay_other": "निलंबन के दौरान आपका वेतन कानून और आपके अनुबंध के अनुसार होगा।",
        "suspension_end": ("निलंबन की समाप्ति", "आपका निलंबन {end} को समाप्त होता है। कृपया {back} को काम पर आएं।"),
        "penalty": ("दंड आदेश",
                    "आरोपों, आपके उत्तर{inquiry} पर विचार किया गया है। निम्नलिखित दंड दिया जाता है:\n\n"
                    "{penalty}\n\nआप {days} दिनों के भीतर {authority} को एचआर ऐप ('मेरे केस') से अपील कर सकते हैं।"),
        "with_inquiry": " और जांच के निष्कर्षों",
        "closed": ("मामले की समाप्ति", "{why}"),
        "why": {"reply_accepted": "आपका उत्तर स्वीकार कर लिया गया है। मामला बंद किया जाता है और कोई कार्रवाई नहीं होगी।",
                "no_case": "आरोप सिद्ध नहीं हुए। मामला बंद किया जाता है और कोई कार्रवाई नहीं होगी।",
                "withdrawn": "मामला वापस लेकर बंद किया जाता है। कोई कार्रवाई नहीं होगी।",
                "counselled": "इस विषय पर आपको परामर्श दिया गया। मामला बंद है और कोई दंड नहीं दिया गया।"},
        "appeal": ("आपकी अपील पर निर्णय", "{authority} ने आपकी अपील पर विचार किया है।\n\n{result}"),
        "result": {"upheld": "दंड यथावत रहेगा।", "modified": "दंड बदलकर यह किया जाता है: {penalty}",
                   "set_aside": "दंड रद्द किया जाता है। मामला बंद है।"},
        "p": {"oral_warning": "मौखिक चेतावनी, जो {until} तक आपके रिकॉर्ड में रहेगी।",
              "written_warning": "लिखित चेतावनी, जो {until} तक आपके रिकॉर्ड में रहेगी।",
              "final_warning": "अंतिम चेतावनी, जो {until} तक आपके रिकॉर्ड में रहेगी। आगे उल्लंघन होने पर सेवा "
                               "समाप्त की जा सकती है।",
              "fine": "{amount} का जुर्माना, जो {month} के वेतन से काटा जाएगा।",
              "suspension": "{days} दिनों का बिना वेतन निलंबन, {start} से {end} तक।",
              "stop_increment": "आपकी अगली वेतन वृद्धि {until} तक रोकी जाती है।",
              "stop_promotion": "{until} तक आपको पदोन्नति के लिए नहीं माना जाएगा।",
              "termination": "सेवा से बर्खास्तगी। आपका अंतिम कार्य दिवस {end} है।"},
        "authority_hr": "एचआर प्रमुख",
    },
    "ar": {
        "ref": "المرجع", "date": "التاريخ", "to": "إلى", "for": "عن {company}", "hr": "الموارد البشرية",
        "sign": "يرجى الإقرار باستلام هذا الخطاب في تطبيق الموارد البشرية، ضمن قسم قضاياي.",
        "rule": "القاعدة: {rule}", "no_rule": "قواعد السلوك في الشركة",
        "show_cause": ("إنذار بطلب توضيح",
                       "وردنا أنه في {incident} {place}: {charges}\n\nويُعد هذا مخالفة لـ {rule}.\n\n"
                       "يُطلب منك أن توضح كتابيًا، في موعد أقصاه {due}، لماذا لا يُتخذ إجراء تأديبي بحقك. يمكنك الرد "
                       "عبر تطبيق الموارد البشرية (قضاياي) أو كتابيًا إلى الموارد البشرية. وإذا لم يصل ردك حتى ذلك "
                       "الموعد، يُبت في الأمر بناءً على ما هو مسجل."),
        "inquiry": ("إشعار بالتحقيق",
                    "تم النظر في ردك على الإنذار، وسيُجرى تحقيق في المخالفات المنسوبة إليك.\n\n"
                    "المحقق: {officer}\nالجلسة الأولى: {hearing} {where}\n\nيجوز لك أن تصطحب زميلًا لمساعدتك. "
                    "وإذا لم تحضر، فقد يستمر التحقيق في غيابك."),
        "suspension": ("إيقاف عن العمل حتى انتهاء التحقيق",
                       "تم إيقافك عن العمل اعتبارًا من {start} حتى انتهاء التحقيق. لا تحضر إلى العمل خلال فترة "
                       "الإيقاف؛ فقد أُوقف تسجيل حضورك وتصاريح البوابة. ويمكنك الدخول إلى تطبيق الموارد البشرية "
                       "للرد ولمعرفة مواعيد الجلسات.\n\n{pay}"),
        "pay_in": ("ستُصرف لك إعانة معيشية: نصف أجرك خلال أول 90 يومًا، ثم ثلاثة أرباعه بعد ذلك إذا لم يكن التأخير "
                   "بسببك."),
        "pay_other": "يخضع أجرك خلال فترة الإيقاف للقانون ولعقد عملك.",
        "suspension_end": ("انتهاء الإيقاف", "ينتهي إيقافك في {end}. يرجى الحضور إلى العمل في {back}."),
        "penalty": ("قرار بجزاء تأديبي",
                    "تم النظر في المخالفات وفي ردك{inquiry}. وتقرر توقيع الجزاء التالي:\n\n{penalty}\n\n"
                    "يحق لك التظلم خلال {days} إلى {authority} عبر تطبيق الموارد البشرية (قضاياي)."),
        "with_inquiry": " وفي نتائج التحقيق",
        "closed": ("إغلاق الموضوع", "{why}"),
        "why": {"reply_accepted": "تم قبول ردك. أُغلق الموضوع ولن يُتخذ أي إجراء.",
                "no_case": "لم تثبت المخالفات المنسوبة إليك. أُغلق الموضوع ولن يُتخذ أي إجراء.",
                "withdrawn": "تم سحب الموضوع وإغلاقه. لن يُتخذ أي إجراء.",
                "counselled": "تم توجيهك ونصحك بشأن الموضوع. أُغلق الموضوع دون جزاء."},
        "appeal": ("القرار في تظلمك", "نظر {authority} في تظلمك.\n\n{result}"),
        "result": {"upheld": "يبقى الجزاء كما هو.", "modified": "تم تعديل الجزاء إلى: {penalty}",
                   "set_aside": "أُلغي الجزاء وأُغلق الموضوع."},
        "p": {"oral_warning": "لفت نظر شفهي، يبقى في سجلك حتى {until}.",
              "written_warning": "إنذار كتابي، يبقى في سجلك حتى {until}.",
              "final_warning": "إنذار نهائي، يبقى في سجلك حتى {until}. وقد تؤدي أي مخالفة أخرى إلى الفصل.",
              "fine": "غرامة قدرها {amount}، تُخصم من أجرك عن شهر {month}.",
              "suspension": "إيقاف عن العمل دون أجر لمدة {days}، من {start} إلى {end}.",
              "stop_increment": "حرمان من العلاوة الدورية القادمة حتى {until}.",
              "stop_promotion": "حرمان من الترقية حتى {until}.",
              "termination": "الفصل من الخدمة. آخر يوم عمل لك هو {end}."},
        "authority_hr": "رئيس الموارد البشرية",
    },
}

TITLES = {k: {lang: T[lang][k][0] for lang in LANGS} for k in
          ("show_cause", "inquiry", "suspension", "suspension_end", "penalty", "closed", "appeal")}


def lang_for(emp: Employee | None) -> str:
    """Hindi for Hindi and Marathi readers (one script), Arabic for Arabic, else English."""
    lang = ((getattr(emp, "language", None) or "en")[:2]).lower()
    return {"hi": "hi", "mr": "hi", "ar": "ar"}.get(lang, "en")


def _day(d, lang: str) -> str:
    from app.services.messaging import local_months
    if d is None:
        return ""
    if isinstance(d, datetime):
        return local_months(f"{d:%d %b %Y, %H:%M}", lang)
    return local_months(f"{d:%d %b %Y}", lang)


def _ar_days(n) -> str:
    """Arabic counts the noun: يوم واحد, يومان, 3-10 أيام, 11+ يومًا."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return f"{n} أيام"
    return "يوم واحد" if n == 1 else "يومان" if n == 2 else f"{n} أيام" if 3 <= n <= 10 else f"{n} يومًا"


def penalty_text(lang: str, kind: str, **kw) -> str:
    kw = {k: _day(v, lang) if isinstance(v, (date, datetime)) else v for k, v in kw.items()}
    if lang == "ar" and "days" in kw:
        kw["days"] = _ar_days(kw["days"])
    try:
        return T[lang]["p"][kind].format(**kw)
    except (KeyError, IndexError):
        return T["en"]["p"][kind].format(**kw)


def _ltr(v, lang: str):
    """Arabic letters: what HR typed in English stays whole and left to right ("4.2 ... permission.")."""
    if lang != "ar" or not v or not any(c.isascii() and c.isalpha() for c in str(v)):
        return v
    if any("\u0600" <= c <= "\u06ff" for c in str(v)):
        return v
    return f"\u200e{v}\u200e"


def body(case: DisciplineCase, kind: str, lang: str, x: dict) -> tuple[str, str]:
    """(subject, text) of a letter; x holds what the step adds (charges, hearing, penalty, ...)."""
    L = T[lang if lang in LANGS else "en"]
    title, text = L[kind]
    rule = L["rule"].format(rule=_ltr(case.clause, lang)) if case.clause else L["no_rule"]
    f = {"incident": _day(case.incident_date, lang), "place": (f"({_ltr(case.place, lang)})" if case.place else ""),
         "charges": _ltr(x.get("charges") or case.description, lang), "rule": rule, "due": _day(case.reply_due, lang),
         "officer": _ltr(x.get("officer", ""), lang), "hearing": _day(x.get("hearing"), lang),
         "where": f"({_ltr(x['where'], lang)})" if x.get("where") else "", "start": _day(x.get("start"), lang),
         "end": _day(x.get("end"), lang), "back": _day(x.get("back"), lang),
         "pay": L["pay_in"] if case.country == "IN" else L["pay_other"],
         "inquiry": L["with_inquiry"] if x.get("after_inquiry") else "", "penalty": x.get("penalty", ""),
         "days": _ar_days(x.get("days")) if lang == "ar" and x.get("days") else x.get("days", ""), "authority": _ltr(x.get("authority"), lang) or L["authority_hr"],
         "why": L["why"].get(x.get("outcome") or "", ""), "result": ""}
    if kind == "appeal":
        f["result"] = L["result"][x["result"]].format(penalty=x.get("penalty", ""))
    return title, text.format(**f)


def pdf(db: Session, case: DisciplineCase, kind: str, lang: str, by: Employee | None, x: dict) -> bytes:
    from app.core.langs import FONTS, direction
    from app.services import org_scope
    from app.services.payslip_pdf import FONT_DIR, ShapedPDF, _vera
    lang = lang if lang in LANGS else "en"
    L = T[lang]
    emp = db.get(Employee, case.employee_id)
    head = org_scope.letterhead(org_scope.entity_of(db, emp))
    title, text = body(case, kind, lang, x)
    p = ShapedPDF(format="A4")
    regular, bold = _vera()
    p.add_font("vera", "", regular)
    p.add_font("vera", "B", bold)
    fam = "vera"
    if lang in FONTS:
        name, script, language = FONTS[lang]
        p.add_font("main", "", os.path.join(FONT_DIR, f"{name}-Regular.ttf"))
        p.add_font("main", "B", os.path.join(FONT_DIR, f"{name}-Bold.ttf"))
        p.set_fallback_fonts(["vera"], exact_match=False)
        p.set_text_shaping(use_shaping_engine=True, direction=direction(lang), script=script, language=language)
        p.shaped, fam = True, "main"
    rtl = lang == "ar"
    al = "R" if rtl else "L"
    p.set_margins(20, 18, 20)
    p.set_auto_page_break(True, 20)
    p.add_page()
    W = p.w - 40
    p.set_text_color(30, 41, 59)
    p.set_font(fam, "B", 14)                       # Latin text is set left to right, also in Arabic
    p.cell(W, 7, head["name"], align="C", new_x="LMARGIN", new_y="NEXT")
    p.set_font(fam, "", 8.5)
    if head["address"]:
        p.multi_cell(W, 4.2, head["address"].replace("\n", ", "), align="C", new_x="LMARGIN", new_y="NEXT")
    p.set_draw_color(203, 213, 225)
    p.line(20, p.get_y() + 2, p.w - 20, p.get_y() + 2)
    p.ln(6)
    p.set_font(fam, "", 10)
    issued = x.get("issued") or date.today()
    p.cell(W, 5.5, f"{L['ref']}: {case.number}", align=al, new_x="LMARGIN", new_y="NEXT")
    p.cell(W, 5.5, f"{L['date']}: {_day(issued, lang)}", align=al, new_x="LMARGIN", new_y="NEXT")
    p.ln(3)
    p.cell(W, 5.5, f"{L['to']}:", align=al, new_x="LMARGIN", new_y="NEXT")
    p.set_font(fam, "B", 10.5)
    p.cell(W, 5.5, f"{emp.name} ({emp.employee_code or emp.id})", align=al, new_x="LMARGIN", new_y="NEXT")
    p.set_font(fam, "", 9.5)
    who = ", ".join(v for v in (emp.designation, emp.department) if v)
    if who:
        p.cell(W, 5, who, align=al, new_x="LMARGIN", new_y="NEXT")
    p.ln(4)
    p.set_font(fam, "B", 12)
    p.cell(W, 7, title, align="C", new_x="LMARGIN", new_y="NEXT")
    p.ln(2)
    p.set_font(fam, "", 10.5)
    for para in text.split("\n"):
        if para.strip():
            p.multi_cell(W, 5.6, para, align=al, new_x="LMARGIN", new_y="NEXT")
        else:
            p.ln(2.5)
    p.ln(8)
    p.set_font(fam, "", 10.5)
    company = head["name"] + ("\u200e" if rtl else "")      # keeps "Ltd." whole inside Arabic
    p.cell(W, 5.5, L["for"].format(company=company), align=al, new_x="LMARGIN", new_y="NEXT")
    p.ln(10)
    p.set_font(fam, "B", 10.5)
    p.cell(W, 5.5, by.name if by else "", align=al, new_x="LMARGIN", new_y="NEXT")
    p.set_font(fam, "", 10)
    p.cell(W, 5.5, L["hr"], align=al, new_x="LMARGIN", new_y="NEXT")
    p.ln(8)
    p.set_font(fam, "", 8.5)
    p.set_text_color(71, 85, 105)
    p.multi_cell(W, 4.5, L["sign"], align=al, new_x="LMARGIN", new_y="NEXT")
    return bytes(p.output())
